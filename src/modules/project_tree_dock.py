from PyQt6.QtCore import QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette
from PyQt6.QtWidgets import (
    QHeaderView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from src.i18n import t
from src.ui.app_icons import app_icon, tinted_icon
from src.ui.widgets.base_dock_widget import BaseDockWidget

# Роль, в которой узел дерева хранит путь ПАПКИ (для узлов-папок); файлы
# хранят своё имя в UserRole (как и раньше) — папка в UserRole хранит None,
# поэтому двойной клик по ней не эмитит fileActivated.
_FOLDER_ROLE = Qt.ItemDataRole.UserRole + 1
# Роль флага «файл несохранён» (индикатор рисует делегат колонки имени).
_DIRTY_ROLE = Qt.ItemDataRole.UserRole + 2

# Иконки дерева: файлы — «описание» (#dd40ff), папки и корень проекта —
# «папка» (#44a6eb), бейджи каналов — стрелки приглушённого цвета темы.
FILE_ICON = lambda: tinted_icon("description", "#dd40ff")
FOLDER_ICON = lambda: tinted_icon("folder", "#44a6eb")
SEND_ICON = lambda: tinted_icon("arrow_upward", "#c8cdd6")
RECEIVE_ICON = lambda: tinted_icon("arrow_downward", "#c8cdd6")

# Индикатор несохранённых изменений (точка перед иконкой файла).
DIRTY_DOT_COLOR = "#e5c07b"
DIRTY_DOT_SIZE = 7

# Отступ уровня вложенности дерева (пиксели, задан пользователем).
TREE_INDENT = 20
# Минимальная ширина дерева — примерно на имя файла (индикаторы каналов
# при сжатии могут уходить за край, задано пользователем).
TREE_MIN_WIDTH = 120
# Зазор между иконкой и числом в бейджах каналов (пиксели, задан пользователем).
BADGE_ICON_GAP = 8
BADGE_ICON_SIZE = 16
# Бейдж каналов: скруглённая подложка тёмно-серого цвета (задан пользователем).
BADGE_BACKGROUND = "#3a3d46"
BADGE_RADIUS = 7
BADGE_PADDING = 7


class _Tree(QTreeWidget):
    """QTreeWidget без рамки фокуса: стиль рисует светлый контур вокруг
    текущей строки (PE_FrameFocusRect) — в браузере проекта он выглядит
    как белая обводка выделенной строки, отключается снятием State_HasFocus
    перед штатной отрисовкой строки (навигация стрелками не страдает)."""

    def drawRow(self, painter, options, index) -> None:
        options.state &= ~QStyle.StateFlag.State_HasFocus
        super().drawRow(painter, options, index)


class _FileNameDelegate(QStyledItemDelegate):
    """Рисует колонку имени: [точка несохранённости] [иконка] [название].

    Точка рисуется ПЕРЕД иконкой только у несохранённых файлов, но место
    под неё резервируется всегда — иконка не смещается при появлении/исчез-
    новении точки. Текст эллипсируется, если колонка сжата."""

    DOT_GAP = 4
    ICON_GAP = 5
    ICON_SIZE = 16

    def sizeHint(self, option, index) -> QSize:
        base = super().sizeHint(option, index)
        return QSize(base.width() + DIRTY_DOT_SIZE + self.DOT_GAP, base.height())

    def paint(self, painter: QPainter, option, index) -> None:
        option.widget.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        icon = QIcon(index.data(Qt.ItemDataRole.DecorationRole))
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        dirty = bool(index.data(_DIRTY_ROLE))
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        x = rect.left() + 2

        if dirty:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(DIRTY_DOT_COLOR))
            dot_y = rect.center().y() - DIRTY_DOT_SIZE // 2
            painter.drawRoundedRect(QRect(int(x), int(dot_y), DIRTY_DOT_SIZE, DIRTY_DOT_SIZE), 3, 3)
        x += DIRTY_DOT_SIZE + self.DOT_GAP

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pixmap = icon.pixmap(self.ICON_SIZE, self.ICON_SIZE)
        painter.drawPixmap(int(x), rect.center().y() - self.ICON_SIZE // 2, pixmap)
        x += self.ICON_SIZE + self.ICON_GAP

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        ))
        painter.setFont(option.font)
        from PyQt6.QtGui import QFontMetrics

        metrics = QFontMetrics(option.font)
        available = max(0, rect.right() - int(x))
        painter.drawText(QRect(int(x), rect.top(), available, rect.height()),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         metrics.elidedText(text, Qt.TextElideMode.ElideRight, available))
        painter.restore()


class _BadgeDelegate(QStyledItemDelegate):
    """Рисует бейдж канала: скруглённая подложка тёмно-серого цвета, внутри
    — иконка и число с ФИКСИРОВАННЫМ зазором (`BADGE_ICON_GAP`); композиция
    выравнивается по правому краю колонки. Штатная отрисовка «иконка+текст»
    в ячейке не даёт управлять ни зазором, ни подложкой, поэтому всё рисуется
    вручную поверх фоновой отрисовки стиля. Пустое значение (колонка без
    настройки) не рисуется вовсе."""

    def __init__(self, icon: QIcon, parent=None):
        super().__init__(parent)
        self._icon = icon

    def sizeHint(self, option, index) -> QSize:
        """Ширина колонки по контенту: штатный хинт текста + подложка бейджа
        (иконку рисует сам делегат, в штатный sizeHint она не входит)."""
        base = super().sizeHint(option, index)
        if not index.data(Qt.ItemDataRole.DisplayRole):
            return base
        return QSize(base.width() + 2 * BADGE_PADDING, base.height())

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
        from PyQt6.QtGui import QFontMetrics

        metrics = QFontMetrics(option.font)
        text_width = metrics.horizontalAdvance(text)
        badge_height = BADGE_ICON_SIZE + 4
        badge_width = BADGE_ICON_SIZE + BADGE_ICON_GAP + text_width + 2 * BADGE_PADDING
        badge_rect = QRect(
            option.rect.right() - badge_width + 1,
            option.rect.center().y() - badge_height // 2,
            badge_width,
            badge_height,
        )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(BADGE_BACKGROUND))
        painter.drawRoundedRect(badge_rect, BADGE_RADIUS, BADGE_RADIUS)

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.setPen(option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        ))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        icon_x = badge_rect.left() + BADGE_PADDING
        baseline = badge_rect.center().y() + (metrics.ascent() - metrics.descent()) // 2
        painter.drawPixmap(
            icon_x, badge_rect.center().y() - BADGE_ICON_SIZE // 2,
            self._icon.pixmap(BADGE_ICON_SIZE, BADGE_ICON_SIZE),
        )
        painter.drawText(icon_x + BADGE_ICON_SIZE + BADGE_ICON_GAP, baseline, text)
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

        self.tree = _Tree(self.content)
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
        # Минимальная ширина дерева — примерно на имя файла (индикаторы
        # каналов при сжатии могут уходить за край, задано пользователем).
        self.tree.setMinimumWidth(TREE_MIN_WIDTH)
        # Колонка имени: точка несохранённости ПЕРЕД иконкой + название.
        self.tree.setItemDelegateForColumn(0, _FileNameDelegate(self.tree))
        # Бейджи каналов рисует делегат: скруглённая подложка, иконка и число
        # с фиксированным зазором 8px, композиция у правого края колонки.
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
                item = QTreeWidgetItem([filename.rsplit("/", 1)[-1]])
                item.setIcon(0, FILE_ICON())
                item.setData(0, Qt.ItemDataRole.UserRole, filename)
                # Индикатор несохранённости рисует делегат колонки имени
                # (точка перед иконкой) — текст остаётся чистым.
                if filename in project.dirty:
                    item.setData(0, _DIRTY_ROLE, True)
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
