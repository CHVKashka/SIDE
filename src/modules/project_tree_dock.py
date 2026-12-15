from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPalette
from PyQt6.QtWidgets import QHeaderView, QMenu, QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem

from src.i18n import t
from src.ui.app_icons import app_icon, tinted_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget

# Роль, в которой узел дерева хранит путь ПАПКИ (для узлов-папок); файлы
# хранят своё имя в UserRole (как и раньше) — папка в UserRole хранит None,
# поэтому двойной клик по ней не эмитит fileActivated.
_FOLDER_ROLE = Qt.ItemDataRole.UserRole + 1

# Иконки дерева: файлы — «описание» (#dd40ff), папки и корень проекта —
# «папка» (#44a6eb), бейджи каналов — стрелки приглушённого цвета темы.
FILE_ICON = lambda: tinted_icon("description", "#dd40ff")
FOLDER_ICON = lambda: tinted_icon("folder", "#44a6eb")
SEND_ICON = lambda: tinted_icon("arrow_upward", "#c8cdd6")
RECEIVE_ICON = lambda: tinted_icon("arrow_downward", "#c8cdd6")

# Отступ уровня вложенности дерева (пиксели, задан пользователем).
TREE_INDENT = 20
# Минимальная ширина дерева: отступ + две колонки бейджей (по ~42px с
# иконкой, зазором и числом) + минимум на эллипсис названия. Достаточно,
# чтобы при полном сжатии бейджи подходили к названию вплотную.
TREE_MIN_WIDTH = 150
# Зазор между иконкой и числом в бейджах каналов (пиксели, задан пользователем).
BADGE_ICON_GAP = 8
BADGE_ICON_SIZE = 16


class _BadgeDelegate(QStyledItemDelegate):
    """Рисует бейдж канала «иконка + число» с ФИКСИРОВАННЫМ зазором
    (`BADGE_ICON_GAP`), выравнивая композицию по правому краю колонки.

    Штатная отрисовка «иконка+текст» в ячейке не даёт управлять зазором
    (24dp у Material-иконки добавляют внутренние поля), поэтому иконка и
    число рисуются вручную. Сначала отрисовывается фон/выделение ячейки
    средствами стиля, затем поверх — композиция бейджа. Пустое значение
    (колонка без настройки) не рисуется вовсе."""

    def __init__(self, icon: QIcon, parent=None):
        super().__init__(parent)
        self._icon = icon

    def sizeHint(self, option, index) -> QSize:
        """Ширина колонки по контенту: штатный хинт текста + зазор + иконка
        (иконку рисует сам делегат, в штатный sizeHint она не входит)."""
        base = super().sizeHint(option, index)
        if not index.data(Qt.ItemDataRole.DisplayRole):
            return base
        return QSize(base.width() + BADGE_ICON_GAP + BADGE_ICON_SIZE, base.height())

    def paint(self, painter, option, index) -> None:
        text = index.data(Qt.ItemDataRole.DisplayRole)
        # Фон/выделение рисует стиль даже для пустых бейджей.
        option.widget.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        if not text:
            return
        painter.save()
        painter.setFont(option.font)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        ))
        from PyQt6.QtGui import QFontMetrics

        metrics = QFontMetrics(option.font)
        text_width = metrics.horizontalAdvance(text)
        icon_x = option.rect.right() - text_width - BADGE_ICON_GAP - BADGE_ICON_SIZE + 1
        text_x = option.rect.right() - text_width + 1
        baseline = option.rect.center().y() + (metrics.ascent() - metrics.descent()) // 2
        painter.drawPixmap(
            icon_x, option.rect.center().y() - BADGE_ICON_SIZE // 2,
            self._icon.pixmap(BADGE_ICON_SIZE, BADGE_ICON_SIZE),
        )
        painter.drawText(text_x, baseline, text)
        # restore, а не end(): painter принадлежит Qt и должен остаться активным
        painter.restore()


def send_channel_count(project, filename: str) -> int:
    """Сколько каналов файл ИСПОЛЬЗУЕТ ДЛЯ ОТПРАВКИ другим файлам
    (сумма числовых и логических каналов его настройки трансляции)."""
    config = project.broadcast.get(filename)
    if config is None:
        return 0
    return len(config.numbers) + len(config.bools)


def receive_channel_count(project, filename: str) -> int:
    """Сколько каналов файл ПРИНИМАЕТ от других файлов (сумма настроенных
    каналов приёма по всем источникам)."""
    config = project.receive.get(filename)
    if config is None:
        return 0
    return sum(len(channels) for channels in config.numbers.values()) + \
        sum(len(channels) for channels in config.bools.values())


class ProjectTreeDock(BaseDockWidget):
    """Док-окно «Проект»: корневой узел с именем проекта, внутри — файлы
    (с иконкой) и папки любой глубины, включая пустые (они есть только на
    диске — см. `Project.list_folder_paths`).

    В колонках справа у файлов показано, сколько каналов занято под обмен
    данными между файлами: стрелка вниз + число (приём, настройки «Принять»
    в доке ввода) и стрелка вверх + число (отправка, «Трансляция» в доке
    вывода). Пустые значения не рисуются.

    Двойной клик по файлу эмитит `fileActivated` — `MainWindow` открывает
    его в редакторе. Контекстное меню (ПКМ): «Добавить» (подменю — Lua файл
    или Папка, в кликнутую папку / рядом с файлом / в корень), «Настройка
    библиотек», «Переименовать» и «Удалить» — для файлов и папок. Меню
    эмитит сигналы — фактическое изменение проекта и его сохранение на диск
    делает `MainWindow`.

    Развёрнутость папок переживает `refresh()` (переименование/удаление
    файлов пересобирает дерево) и сбрасывается только на новом проекте
    (`show_project`).
    """

    DEFAULT_AREA = Qt.DockWidgetArea.LeftDockWidgetArea

    fileActivated = pyqtSignal(str)
    luaAddRequested = pyqtSignal(str)        # путь папки, куда добавить
    folderAddRequested = pyqtSignal(str)
    fileLibrarySettingsRequested = pyqtSignal(str)
    fileRenameRequested = pyqtSignal(str)
    fileRemoveRequested = pyqtSignal(str)
    folderRenameRequested = pyqtSignal(str)
    folderRemoveRequested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(t("dock.project_tree.title"), parent)

    def _setup_ui(self) -> None:
        self._expanded_folders: set[str] = set()
        self._folder_keys: set[str] = set()

        self.tree = QTreeWidget(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        # Отступ уровня вложенности задан пользователем (20px).
        self.tree.setIndentation(TREE_INDENT)
        # Колонка имени тянется; бейджи каналов — узкие колонки, упакованные
        # у ПРАВОГО края строки (stretch последней секции выключен, иначе
        # колонка отправки разъезжается на всю ширину).
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        # Минимальная ширина дерева — по самому сжатому разумному виду:
        # отступ уровня + две колонки бейджей + минимум на эллипсис названия.
        # Название при полном сжатии эллипсируется и бейджи подходят к нему
        # вплотную (задано пользователем); перекрытия нет — колонки не
        # накладываются друг на друга никогда.
        self.tree.setMinimumWidth(TREE_MIN_WIDTH)
        # Бейджи каналов рисует делегат: иконка и число с фиксированным
        # зазором 8px, композиция выровнена по правому краю колонки.
        self.tree.setItemDelegateForColumn(1, _BadgeDelegate(RECEIVE_ICON(), self.tree))
        self.tree.setItemDelegateForColumn(2, _BadgeDelegate(SEND_ICON(), self.tree))
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_folder_expanded)
        self.tree.itemCollapsed.connect(self._on_folder_collapsed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project) -> None:
        self._expanded_folders.clear()
        self.refresh(project)
        self.tree.expandAll()
        # expandAll() разворачивает программно и не эмитит itemExpanded —
        # фиксируем состояние руками, чтобы первый refresh() не свернул всё
        # ("" — корень проекта: его раскрытость отслеживается наравне с папками).
        self._expanded_folders |= set(self._folder_keys)
        self._expanded_folders.add("")

    def show_no_project(self) -> None:
        self.tree.clear()
        self._expanded_folders.clear()
        self._folder_keys.clear()

    def refresh(self, project) -> None:
        previous_folders = self._folder_keys
        self.tree.clear()
        self._folder_keys = set()
        folder_nodes: dict[str, QTreeWidgetItem] = {}

        root = QTreeWidgetItem([project.name])
        root.setIcon(0, FOLDER_ICON())
        root.setData(0, Qt.ItemDataRole.UserRole, None)
        root.setData(0, _FOLDER_ROLE, "")
        # Раскрытость корня переживает refresh наравне с папками — иначе
        # каждое обновление (например, смена бейджей каналов) сворачивало
        # дерево до корневой папки. ВАЖНО: setExpanded вызывается ПОСЛЕ
        # вставки элемента в дерево — флаг на ещё не вставленном корневом
        # элементе при вставке сбрасывается (у папок ниже вызов уже стоит
        # после addChild, поэтому они работали).
        self.tree.addTopLevelItem(root)
        root.setExpanded("" in self._expanded_folders)

        folder_paths = set(project.list_folder_paths()) | {
            "/".join(filename.split("/")[:-1])
            for filename in project.list_file_names()
            if "/" in filename
        }

        def folder_node(key: str) -> QTreeWidgetItem:
            """Узел папки с созданием недостающих родителей («a/b» без «a»)."""
            if key in folder_nodes:
                return folder_nodes[key]
            parts = key.split("/")
            parent = root if len(parts) == 1 else folder_node("/".join(parts[:-1]))
            node = QTreeWidgetItem([parts[-1]])
            node.setIcon(0, FOLDER_ICON())
            node.setData(0, Qt.ItemDataRole.UserRole, None)
            node.setData(0, _FOLDER_ROLE, key)
            parent.addChild(node)
            # Состояние переживает refresh; новая папка (добавлена файлом или
            # с диска) показывается развёрнутой, чтобы её сразу было видно.
            node.setExpanded(key in self._expanded_folders or key not in previous_folders)
            self._folder_keys.add(key)
            folder_nodes[key] = node
            return node

        # Внутри каждой папки порядок: сначала файлы, затем подпапки
        # (корень проекта -> основные файлы -> сторонние папки).
        all_folders = sorted(folder_paths)
        files_by_folder: dict[str, list[str]] = {}
        for filename in sorted(project.list_file_names()):
            parent_key = "/".join(filename.split("/")[:-1])
            files_by_folder.setdefault(parent_key, []).append(filename)
        subfolders_by_folder: dict[str, list[str]] = {}
        for key in all_folders:
            parent_key = "/".join(key.split("/")[:-1])
            subfolders_by_folder.setdefault(parent_key, []).append(key)

        def build(parent_item, folder_key: str) -> None:
            for filename in files_by_folder.get(folder_key, []):
                label = f"{filename.rsplit('/', 1)[-1]} •" if filename in project.dirty \
                    else filename.rsplit("/", 1)[-1]
                item = QTreeWidgetItem([label])
                item.setIcon(0, FILE_ICON())
                item.setData(0, Qt.ItemDataRole.UserRole, filename)
                parent_item.addChild(item)
                self._fill_channel_badges(item, project, filename)
            for key in subfolders_by_folder.get(folder_key, []):
                # folder_node сам прикрепляет узел к родителю (в т.ч. рекурсивно
                # создавая недостающих родителей)
                build(folder_node(key), key)

        build(root, "")

    def _fill_channel_badges(self, item: QTreeWidgetItem, project, filename: str) -> None:
        """Колонки 1/2: число каналов приёма (стрелка вниз) и отправки
        (стрелка вверх) — рисует делегат (_BadgeDelegate): иконка и число
        с фиксированным зазором, по правому краю колонки. Ноль/нет настройки
        — пустая колонка."""
        receive = receive_channel_count(project, filename)
        send = send_channel_count(project, filename)
        if receive:
            item.setText(1, str(receive))
            item.setToolTip(1, t("project_tree.receive_tooltip", count=receive))
        if send:
            item.setText(2, str(send))
            item.setToolTip(2, t("project_tree.send_tooltip", count=send))

    def _on_folder_expanded(self, item: QTreeWidgetItem) -> None:
        self._expanded_folders.add(item.data(0, _FOLDER_ROLE))

    def _on_folder_collapsed(self, item: QTreeWidgetItem) -> None:
        self._expanded_folders.discard(item.data(0, _FOLDER_ROLE))

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileActivated.emit(filename)

    def _on_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        filename = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        folder = item.data(0, _FOLDER_ROLE) if item else None
        if item is not None:
            self.tree.setCurrentItem(item)

        # «Добавить» попадает в кликнутую папку; на файле — в папку этого
        # файла (новый файл обычно создают рядом с текущим); на корне и
        # пустом месте — в корень проекта.
        if folder is not None:
            add_target = str(folder)
        elif filename and "/" in filename:
            add_target = filename.rsplit("/", 1)[0]
        else:
            add_target = ""

        menu = QMenu(self.tree)
        add_menu = menu.addMenu(app_icon("add"), t("project_tree.add_file"))
        add_menu.addAction(t("project_tree.add_lua")).triggered.connect(
            lambda: self.luaAddRequested.emit(add_target))
        add_menu.addAction(t("project_tree.add_folder")).triggered.connect(
            lambda: self.folderAddRequested.emit(add_target))

        if filename:
            if filename.lower().endswith(".lua"):
                menu.addAction(t("project_tree.library_settings")).triggered.connect(
                    lambda: self.fileLibrarySettingsRequested.emit(filename))
            menu.addAction(t("project_tree.rename")).triggered.connect(
                lambda: self.fileRenameRequested.emit(filename))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.fileRemoveRequested.emit(filename))
        elif folder is not None:
            menu.addAction(t("project_tree.rename")).triggered.connect(
                lambda: self.folderRenameRequested.emit(folder))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.folderRemoveRequested.emit(folder))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    @staticmethod
    def _context_add_target(item) -> str:
        """Папка для «Добавить» из контекстного меню: кликнутая папка,
        папка кликнутого файла (новый файл обычно создают рядом с текущим)
        или корень проекта."""
        if item is None:
            return ""
        folder = item.data(0, _FOLDER_ROLE)
        if folder is not None:
            return str(folder)
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename and "/" in filename:
            return filename.rsplit("/", 1)[0]
        return ""
