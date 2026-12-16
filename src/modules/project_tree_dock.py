from PyQt6.QtCore import QEvent, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetrics, QIcon, QPainter, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView,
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
# Роли чисел каналов приёма/отправки (бейдж рисует делегат колонки имени).
_RECEIVE_ROLE = Qt.ItemDataRole.UserRole + 3
_SEND_ROLE = Qt.ItemDataRole.UserRole + 4
# Роль состояния файла для цветной точки в бейдже: idle/running/error.
_STATUS_ROLE = Qt.ItemDataRole.UserRole + 5
# Роль флага «файл библиотеки» (узел в разделе «Библиотеки»).
_LIBRARY_ROLE = Qt.ItemDataRole.UserRole + 6
# Роль флага «корень раздела библиотек» в дереве проекта.
_LIBRARY_ROOT_ROLE = Qt.ItemDataRole.UserRole + 7

# Иконки дерева: файлы — «описание» (#dd40ff), папки и корень проекта —
# «папка» (#44a6eb), бейджи каналов — стрелки приглушённого цвета темы.
FILE_ICON = lambda: tinted_icon("description", "#dd40ff")
FOLDER_ICON = lambda: tinted_icon("folder", "#44a6eb")
# Библиотеки в дереве проекта — зелёные иконки (папка и файл).
LIBRARY_FOLDER_ICON = lambda: tinted_icon("folder", "#4caf50")
LIBRARY_FILE_ICON = lambda: tinted_icon("description", "#4caf50")
SEND_ICON = lambda: tinted_icon("arrow_upward", "#c8cdd6")
RECEIVE_ICON = lambda: tinted_icon("arrow_downward", "#c8cdd6")
# Маленькая стрелка «индикаторы скрыты» (когда бейдж не помещается в строку).
HIDDEN_BADGE_ARROW_ICON = lambda: tinted_icon("arrow_forward_ios", "#c8cdd6")
HIDDEN_BADGE_ARROW_ICON_HOVER = lambda: tinted_icon("arrow_forward_ios", "#e3e3e3")

# Индикатор несохранённых изменений (точка перед иконкой файла).
DIRTY_DOT_COLOR = "#e5c07b"
DIRTY_DOT_SIZE = 7

# Геометрия колонки имени: [отступ] [точка] [иконка] [название].
NAME_LEFT_PADDING = 2
NAME_DOT_GAP = 4
NAME_ICON_GAP = 5
NAME_ICON_SIZE = 16
NAME_TEXT_OFFSET = (
    NAME_LEFT_PADDING + DIRTY_DOT_SIZE + NAME_DOT_GAP + NAME_ICON_SIZE + NAME_ICON_GAP
)

# Отступ уровня вложенности дерева (пиксели, задан пользователем).
TREE_INDENT = 20
# Минимальная ширина дерева — примерно на имя файла (бейдж каналов при
# сжатии скрывается и уходит в подсказку, задано пользователем).
TREE_MIN_WIDTH = 120
# Зазор между иконкой и числом в бейджах каналов (пиксели, задан пользователем).
BADGE_ICON_GAP = 8
BADGE_ICON_SIZE = 16
# Бейдж каналов: скруглённая подложка тёмно-серого цвета (задан пользователем).
BADGE_BACKGROUND = "#3a3d46"
# Чуть более светлая подложка бейджа при наведении на строку/название файла.
BADGE_BACKGROUND_HOVER = "#4a4e59"
# Насколько светлее делать подложку бейджа у выбранной строки относительно
# цвета выделения (accent темы): 115 = на 15% светлее.
SELECTED_BADGE_LIGHTEN = 115
BADGE_RADIUS = 7
BADGE_PADDING = 7
# Зазор между индикаторами приёма и отправки внутри одного бейджа.
BADGE_INDICATOR_GAP = 8
# Зазор между названием и бейджем, а также отступ бейджа от правого края.
BADGE_NAME_GAP = 8
BADGE_RIGHT_MARGIN = 2
BADGE_HEIGHT = BADGE_ICON_SIZE + 4
# Размер и зазор маленькой стрелки скрытых индикаторов.
HIDDEN_BADGE_ARROW_SIZE = 12
HIDDEN_BADGE_ARROW_GAP = 4

# Цветная точка состояния файла слева от индикаторов каналов.
STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_ERROR = "error"
STATUS_DOT_SIZE = 7
STATUS_DOT_GAP = 6
STATUS_DOT_COLORS = {
    STATUS_IDLE: "#8a8f99",     # серое — статичное состояние по умолчанию
    STATUS_RUNNING: "#4caf50",  # зелёное — файл запущен
    STATUS_ERROR: "#e05252",    # красное — файл выпал в ошибку при работе
}


def _indicator_width(metrics: QFontMetrics, text: str) -> int:
    """Ширина одного индикатора бейджа: иконка + зазор + число."""
    return BADGE_ICON_SIZE + BADGE_ICON_GAP + metrics.horizontalAdvance(text)


def _badge_width(
    metrics: QFontMetrics,
    receive: int,
    send: int,
    status: str = STATUS_IDLE,
) -> int:
    """Ширина бейджа: точка состояния + индикаторы приёма/отправки.

    0 — бейджа нет (нет индикаторов и состояние статичное). Точка состояния
    рисуется всегда, когда бейдж есть; для файла без каналов бейдж с одной
    точкой показывается только в активном/ошибочном состоянии."""
    widths = []
    if receive:
        widths.append(_indicator_width(metrics, str(receive)))
    if send:
        widths.append(_indicator_width(metrics, str(send)))
    show_dot = bool(widths) or status != STATUS_IDLE
    if not show_dot:
        return 0
    content = STATUS_DOT_SIZE
    if widths:
        content += STATUS_DOT_GAP + sum(widths) + BADGE_INDICATOR_GAP * (len(widths) - 1)
    return 2 * BADGE_PADDING + content


def _badge_fits(
    available_width: int,
    text_width: int,
    metrics: QFontMetrics,
    receive: int,
    send: int,
    status: str = STATUS_IDLE,
) -> bool:
    """Помещается ли бейдж справа от полного названия в строке шириной
    `available_width` (без учёта отступа уровня дерева)."""
    badge_width = _badge_width(metrics, receive, send, status)
    if not badge_width:
        return False
    badge_left = available_width - BADGE_RIGHT_MARGIN - badge_width
    return NAME_TEXT_OFFSET + text_width + BADGE_NAME_GAP <= badge_left


def _badge_rect(row_rect: QRect, badge_width: int) -> QRect:
    """Прямоугольник бейджа у правого края строки.

    Высота ограничена высотой строки: бейдж не должен вылезать за выделенную
    область строки (иначе он выглядит не ровно относительно неё)."""
    badge_height = min(BADGE_HEIGHT, row_rect.height())
    badge_left = row_rect.left() + row_rect.width() - BADGE_RIGHT_MARGIN - badge_width
    return QRect(
        badge_left,
        row_rect.top() + (row_rect.height() - badge_height) // 2,
        badge_width,
        badge_height,
    )


def _badge_tooltip(receive: int, send: int, status: str = STATUS_IDLE) -> str:
    """Текст всплывающей подсказки для скрытого бейджа."""
    lines = []
    if receive:
        lines.append(f"↓ {t('project_tree.receive_tooltip', count=receive)}")
    if send:
        lines.append(f"↑ {t('project_tree.send_tooltip', count=send)}")
    if status == STATUS_RUNNING:
        lines.append(t("project_tree.status_running"))
    elif status == STATUS_ERROR:
        lines.append(t("project_tree.status_error"))
    return "\n".join(lines)


def _selected_badge_color(selection_color: QColor) -> QColor:
    """Подложка бейджа у выбранной строки — чуть светлее цвета выделения."""
    return selection_color.lighter(SELECTED_BADGE_LIGHTEN)


def _paint_badge(
    painter: QPainter,
    badge_rect: QRect,
    metrics: QFontMetrics,
    receive: int,
    send: int,
    text_color: QColor,
    hovered: bool = False,
    status: str = STATUS_IDLE,
    selected: bool = False,
    selected_color: QColor | None = None,
) -> None:
    """Рисует скруглённую подложку бейджа, точку состояния и индикаторы."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    if selected and selected_color is not None:
        background = selected_color
    elif hovered:
        background = QColor(BADGE_BACKGROUND_HOVER)
    else:
        background = QColor(BADGE_BACKGROUND)
    painter.setBrush(background)
    painter.drawRoundedRect(badge_rect, BADGE_RADIUS, BADGE_RADIUS)
    # Цветная точка состояния — левее индикаторов приёма/отправки.
    dot_color = QColor(STATUS_DOT_COLORS.get(status, STATUS_DOT_COLORS[STATUS_IDLE]))
    dot_y = badge_rect.top() + (badge_rect.height() - STATUS_DOT_SIZE) // 2
    painter.setBrush(dot_color)
    painter.drawEllipse(QRectF(badge_rect.left() + BADGE_PADDING, dot_y, STATUS_DOT_SIZE, STATUS_DOT_SIZE))
    painter.setPen(text_color)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    baseline = badge_rect.top() + (badge_rect.height() + metrics.ascent() - metrics.descent()) // 2
    icon_y = badge_rect.top() + (badge_rect.height() - BADGE_ICON_SIZE) // 2
    x = badge_rect.left() + BADGE_PADDING + STATUS_DOT_SIZE
    indicators = []
    if receive:
        indicators.append((RECEIVE_ICON(), str(receive)))
    if send:
        indicators.append((SEND_ICON(), str(send)))
    if indicators:
        x += STATUS_DOT_GAP
    for index, (icon, text) in enumerate(indicators):
        if index:
            x += BADGE_INDICATOR_GAP
        painter.drawPixmap(
            x,
            icon_y,
            icon.pixmap(BADGE_ICON_SIZE, BADGE_ICON_SIZE),
        )
        x += BADGE_ICON_SIZE + BADGE_ICON_GAP
        painter.drawText(x, baseline, text)
        x += metrics.horizontalAdvance(text)
    painter.restore()


class _Tree(QTreeWidget):
    """QTreeWidget без рамки фокуса: стиль рисует светлый контур вокруг
    текущей строки (PE_FrameFocusRect) — в браузере проекта он выглядит
    как белая обводка выделенной строки, отключается снятием State_HasFocus
    перед штатной отрисовкой строки (навигация стрелками не страдает).

    `resized` эмитится при изменении ширины вьюпорта — по нему док
    пересчитывает, помещается ли бейдж в строку, и обновляет подсказки.

    Перетаскивание (ЛКМ) ограничено файлами: `startDrag` запоминает
    исходный узел (файл проекта или библиотеки), `dropEvent` не выполняет
    встроенное перемещение, а эмитит `dropRequested(source, target)` —
    фактическое перемещение и перерисовку делает `MainWindow`."""

    resized = pyqtSignal()
    dropRequested = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_source_item = None

    @staticmethod
    def _is_file_item(item) -> bool:
        """Узел — файл (проекта или библиотеки), а не папка/корень."""
        if item is None:
            return False
        if item.data(0, _LIBRARY_ROOT_ROLE):
            return False
        if item.data(0, _FOLDER_ROLE) is not None:
            return False
        return bool(item.data(0, Qt.ItemDataRole.UserRole))

    def _is_internal_file_drag(self, event) -> bool:
        return event.source() is self and self._is_file_item(self._drag_source_item)

    def startDrag(self, supportedActions) -> None:
        self._drag_source_item = self.currentItem()
        if not self._is_file_item(self._drag_source_item):
            return
        super().startDrag(supportedActions)

    def dragEnterEvent(self, event) -> None:
        if self._is_internal_file_drag(event):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if self._is_internal_file_drag(event):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event) -> None:
        if not self._is_internal_file_drag(event):
            event.ignore()
            return
        source = self._drag_source_item
        if hasattr(event, "position"):
            position = event.position().toPoint()
        else:
            position = event.pos()
        target = self.itemAt(position)
        self.dropRequested.emit(source, target)
        # Не оставляем proposedAction = MoveAction: Qt воспринял бы это как
        # «исходный элемент перемещён» и удалил бы его из дерева визуально.
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def drawRow(self, painter, options, index) -> None:
        options.state &= ~QStyle.StateFlag.State_HasFocus
        super().drawRow(painter, options, index)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()

    def viewportEvent(self, event) -> bool:
        result = super().viewportEvent(event)
        if event.type() == QEvent.Type.Resize:
            self.resized.emit()
        return result

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.resized.emit()


class _FileNameDelegate(QStyledItemDelegate):
    """Рисует колонку имени: [точка несохранённости] [иконка] [название] [бейдж].

    Точка рисуется ПЕРЕД иконкой только у несохранённых файлов, но место
    под неё резервируется всегда — иконка не смещается при появлении/исчез-
    новении точки. Бейдж каналов (подложка + индикаторы приёма/отправки)
    рисуется справа от названия только тогда, когда для него есть место:
    полное название + зазор + бейдж помещаются в строку. Иначе бейдж
    скрывается, а его индикаторы показываются в подсказке при наведении на
    название (см. `ProjectTreeDock._update_badge_tooltips`). Текст
    эллипсируется, если колонка сжата."""

    def sizeHint(self, option, index) -> QSize:
        base = super().sizeHint(option, index)
        return QSize(base.width() + DIRTY_DOT_SIZE + NAME_DOT_GAP, base.height())

    def paint(self, painter: QPainter, option, index) -> None:
        option.widget.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_PanelItemViewItem, option, painter, option.widget
        )
        icon = QIcon(index.data(Qt.ItemDataRole.DecorationRole))
        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        dirty = bool(index.data(_DIRTY_ROLE))
        receive = int(index.data(_RECEIVE_ROLE) or 0)
        send = int(index.data(_SEND_ROLE) or 0)
        status = index.data(_STATUS_ROLE) or STATUS_IDLE
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        x = rect.left() + NAME_LEFT_PADDING

        if dirty:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(DIRTY_DOT_COLOR))
            dot_y = rect.center().y() - DIRTY_DOT_SIZE // 2
            painter.drawRoundedRect(QRect(int(x), int(dot_y), DIRTY_DOT_SIZE, DIRTY_DOT_SIZE), 3, 3)
        x += DIRTY_DOT_SIZE + NAME_DOT_GAP

        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pixmap = icon.pixmap(NAME_ICON_SIZE, NAME_ICON_SIZE)
        painter.drawPixmap(int(x), rect.center().y() - NAME_ICON_SIZE // 2, pixmap)
        x += NAME_ICON_SIZE + NAME_ICON_GAP

        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        text_color = option.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        selected_badge_color = None
        if selected:
            highlight = option.palette.color(QPalette.ColorRole.Highlight)
            selected_badge_color = (
                _selected_badge_color(highlight) if highlight.isValid() else QColor(BADGE_BACKGROUND_HOVER)
            )
        painter.setPen(text_color)
        painter.setFont(option.font)
        metrics = QFontMetrics(option.font)
        text_width = metrics.horizontalAdvance(text)
        badge_width = _badge_width(metrics, receive, send, status)
        badge_rect = None
        arrow_rect = None
        if badge_width and _badge_fits(rect.width(), text_width, metrics, receive, send, status):
            badge_rect = _badge_rect(rect, badge_width)
            badge_left = badge_rect.left()
            available = max(0, badge_left - BADGE_NAME_GAP - int(x))
        elif badge_width:
            # Индикаторы не помещаются — вместо бейджа маленькая стрелка,
            # что подробности доступны в подсказке при наведении на название.
            arrow_left = rect.left() + rect.width() - BADGE_RIGHT_MARGIN - HIDDEN_BADGE_ARROW_SIZE
            arrow_rect = QRect(
                arrow_left,
                rect.top() + (rect.height() - HIDDEN_BADGE_ARROW_SIZE) // 2,
                HIDDEN_BADGE_ARROW_SIZE,
                HIDDEN_BADGE_ARROW_SIZE,
            )
            available = max(0, arrow_left - HIDDEN_BADGE_ARROW_GAP - int(x))
        else:
            available = max(0, rect.right() - int(x))
        painter.drawText(
            QRect(int(x), rect.top(), available, rect.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(text, Qt.TextElideMode.ElideRight, available),
        )
        if badge_rect is not None:
            _paint_badge(
                painter, badge_rect, metrics, receive, send, text_color,
                hovered=hovered, status=status,
                selected=selected, selected_color=selected_badge_color,
            )
        elif arrow_rect is not None:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            arrow_icon = HIDDEN_BADGE_ARROW_ICON_HOVER() if hovered else HIDDEN_BADGE_ARROW_ICON()
            painter.drawPixmap(
                arrow_rect.left(),
                arrow_rect.top(),
                arrow_icon.pixmap(HIDDEN_BADGE_ARROW_SIZE, HIDDEN_BADGE_ARROW_SIZE),
            )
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

    Справа от имени файла показан бейдж каналов: стрелка вниз + число (приём,
    настройки «Принять» в доке ввода) и стрелка вверх + число (отправка,
    «Трансляция» в доке вывода). Бейдж рисуется только тогда, когда для него
    есть место рядом с полным названием; если места нет — он скрывается, а
    его индикаторы показываются во всплывающей подсказке при наведении на
    название. Пустые значения не рисуются.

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
    # Библиотеки в дереве проекта (зелёная папка «Библиотеки»): открытие,
    # создание, вставка/отключение в текущий файл, переименование и удаление.
    libraryOpenRequested = pyqtSignal(str)
    libraryCreateRequested = pyqtSignal()
    libraryApplyRequested = pyqtSignal(str)
    libraryDisableRequested = pyqtSignal(str)
    libraryRenameRequested = pyqtSignal(str)
    libraryDeleteRequested = pyqtSignal(str)
    # Перемещение файлов drag & drop (ЛКМ): файл проекта -> папка проекта,
    # файл проекта -> библиотеки, файл библиотеки -> папка проекта.
    fileMoveRequested = pyqtSignal(str, str)
    fileToLibraryRequested = pyqtSignal(str)
    libraryToProjectRequested = pyqtSignal(str, str)
    # «Открыть в проводнике» / «Копировать путь»: (вид узла, имя).
    openInExplorerRequested = pyqtSignal(str, str)
    copyPathRequested = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(t("dock.project_tree.title"), parent)

    def _setup_ui(self) -> None:
        self._expanded_folders: set[str] = set()
        self._folder_keys: set[str] = set()
        self._file_statuses: dict[str, str] = {}
        self._file_items: dict[str, QTreeWidgetItem] = {}
        # Список библиотек для зелёной папки «Библиотеки»; None — папку не
        # показывать (старые вызовы show_project(project) без библиотек).
        self._libraries: list[str] | None = None
        self._libraries_expanded = True
        self._project = None

        self.tree = _Tree(self.content)
        self.tree.setObjectName("ProjectTreeDock_tree")
        self.tree.setColumnCount(3)
        self.tree.setHeaderHidden(True)
        # Нужно для State_MouseOver в делегате: подсветка бейджа/стрелки при
        # наведении на строку (название файла).
        self.tree.setMouseTracking(True)
        self.tree.viewport().setMouseTracking(True)
        # Отступ уровня вложенности задан пользователем (20px).
        self.tree.setIndentation(TREE_INDENT)
        # Колонка имени тянется на всю ширину; колонки 1/2 — скрытые колонки
        # данных бейджа (числа/подсказки хранятся для совместимости); сам
        # бейдж рисует делегат колонки имени, чтобы он мог скрываться, когда
        # для него нет места. Stretch последней секции выключен, чтобы
        # скрытые колонки не растягивались.
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnHidden(1, True)
        self.tree.setColumnHidden(2, True)
        # Минимальная ширина дерева — примерно на имя файла (индикаторы
        # каналов при сжатии скрываются и уходят в подсказку, задано
        # пользователем).
        self.tree.setMinimumWidth(TREE_MIN_WIDTH)
        # Перетаскивание файлов (ЛКМ): дерево принимает только внутренние
        # перетаскивания файлов; фактическое перемещение делает MainWindow
        # по сигналу dropRequested.
        self.tree.setDragEnabled(True)
        self.tree.setAcceptDrops(True)
        self.tree.setDropIndicatorShown(True)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.tree.setDefaultDropAction(Qt.DropAction.MoveAction)
        # Колонка имени: точка несохранённости ПЕРЕД иконкой + название +
        # бейдж каналов (если помещается).
        self.tree.setItemDelegateForColumn(0, _FileNameDelegate(self.tree))
        self.tree.resized.connect(self._update_badge_tooltips)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_folder_expanded)
        self.tree.itemCollapsed.connect(self._on_folder_collapsed)
        self.tree.dropRequested.connect(self._on_drop_requested)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_context_menu)
        self.content_layout.addWidget(self.tree)

    def show_project(self, project, libraries=None) -> None:
        if libraries is not None:
            self._libraries = list(libraries)
        self._project = project
        self._expanded_folders.clear()
        self._libraries_expanded = True
        self._file_statuses.clear()
        self.refresh(project)
        self.tree.expandAll()
        # expandAll() разворачивает программно и не эмитит itemExpanded —
        # фиксируем состояние руками, чтобы первый refresh() не свернул всё
        # ("" — корень проекта: его раскрытость отслеживается наравне с папками).
        self._expanded_folders |= set(self._folder_keys)
        self._expanded_folders.add("")
        self._libraries_expanded = True

    def show_no_project(self) -> None:
        self.tree.clear()
        self._expanded_folders.clear()
        self._folder_keys.clear()
        self._file_statuses.clear()
        self._file_items.clear()
        self._libraries = None
        self._libraries_expanded = True
        self._project = None

    def set_libraries(self, names) -> None:
        """Обновляет список библиотек в зелёной папке дерева."""
        self._libraries = list(names)
        if self._project is not None:
            self.refresh(self._project)

    def set_file_status(self, filename: str, status: str) -> None:
        """Меняет состояние файла (idle/running/error) — цветную точку в бейдже."""
        if status not in STATUS_DOT_COLORS:
            status = STATUS_IDLE
        self._file_statuses[filename] = status
        item = self._file_items.get(filename)
        if item is not None:
            item.setData(0, _STATUS_ROLE, status)
            self.tree.viewport().update()
        self._update_badge_tooltips()

    def set_file_statuses(self, statuses: dict[str, str]) -> None:
        """Заменяет состояния всех файлов (например, при сбросе/смене проекта)."""
        self._file_statuses = {
            name: status for name, status in statuses.items() if status in STATUS_DOT_COLORS
        }
        for filename, item in self._file_items.items():
            item.setData(0, _STATUS_ROLE, self._file_statuses.get(filename, STATUS_IDLE))
        self.tree.viewport().update()
        self._update_badge_tooltips()

    def refresh(self, project, libraries=None) -> None:
        if libraries is not None:
            self._libraries = list(libraries)
        self._project = project
        libraries_expanded = self._libraries_expanded
        previous_folders = self._folder_keys
        self.tree.clear()
        self._folder_keys = set()
        self._file_items = {}
        existing_files = set(project.list_file_names())
        self._file_statuses = {
            name: status for name, status in self._file_statuses.items() if name in existing_files
        }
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
                item.setData(0, _STATUS_ROLE, self._file_statuses.get(filename, STATUS_IDLE))
                parent_item.addChild(item)
                self._file_items[filename] = item
                self._fill_channel_badges(item, project, filename)
            for key in subfolders_by_folder.get(folder_key, []):
                # folder_node сам прикрепляет узел к родителю (в т.ч. рекурсивно
                # создавая недостающих родителей)
                build(folder_node(key), key)

        build(root, "")

        if self._libraries is not None:
            libraries_root = QTreeWidgetItem([t("project_tree.libraries")])
            libraries_root.setIcon(0, LIBRARY_FOLDER_ICON())
            libraries_root.setData(0, Qt.ItemDataRole.UserRole, None)
            libraries_root.setData(0, _FOLDER_ROLE, None)
            libraries_root.setData(0, _LIBRARY_ROOT_ROLE, True)
            self.tree.addTopLevelItem(libraries_root)
            names = sorted(
                name[:-4] if name.lower().endswith(".lua") else name
                for name in self._libraries
            )
            for name in names:
                item = QTreeWidgetItem([name])
                item.setIcon(0, LIBRARY_FILE_ICON())
                item.setData(0, Qt.ItemDataRole.UserRole, name)
                item.setData(0, _LIBRARY_ROLE, True)
                item.setData(0, _FOLDER_ROLE, None)
                item.setToolTip(0, name)
                libraries_root.addChild(item)
            # Раскрытость папки библиотек переживает refresh; по умолчанию
            # она развёрнута (как и папки проекта).
            libraries_root.setExpanded(libraries_expanded)

        self._update_badge_tooltips()

    def _fill_channel_badges(self, item: QTreeWidgetItem, project, filename: str) -> None:
        """Числа каналов приёма (стрелка вниз) и отправки (стрелка вверх):
        хранятся в ролях колонки имени (их читает делегат) и дублируются в
        скрытых колонках 1/2 для совместимости. Ноль/нет настройки — пусто."""
        receive = receive_channel_count(project, filename)
        send = send_channel_count(project, filename)
        if receive:
            item.setData(0, _RECEIVE_ROLE, receive)
            item.setText(1, str(receive))
            item.setToolTip(1, t("project_tree.receive_tooltip", count=receive))
        if send:
            item.setData(0, _SEND_ROLE, send)
            item.setText(2, str(send))
            item.setToolTip(2, t("project_tree.send_tooltip", count=send))

    def _walk_items(self):
        """Все узлы дерева в порядке обхода (preorder DFS)."""
        def walk(item):
            yield item
            for index in range(item.childCount()):
                yield from walk(item.child(index))

        for index in range(self.tree.topLevelItemCount()):
            yield from walk(self.tree.topLevelItem(index))

    def _update_badge_tooltips(self) -> None:
        """Обновляет подсказку на названии: если бейдж не помещается в
        строку, его индикаторы показываются во всплывающем окне при наведении
        на название; если помещается — подсказка снимается."""
        metrics = QFontMetrics(self.tree.font())
        viewport_width = self.tree.viewport().width()
        for item in self._walk_items():
            # У библиотек нет бейджей каналов — их подсказки (имя/путь) не
            # трогаем, чтобы не затирать их пустой строкой.
            if item.data(0, _LIBRARY_ROOT_ROLE) or item.data(0, _LIBRARY_ROLE):
                continue
            receive = int(item.data(0, _RECEIVE_ROLE) or 0)
            send = int(item.data(0, _SEND_ROLE) or 0)
            status = item.data(0, _STATUS_ROLE) or STATUS_IDLE
            if not receive and not send and status == STATUS_IDLE:
                item.setToolTip(0, "")
                continue
            depth = 0
            parent = item.parent()
            while parent is not None:
                depth += 1
                parent = parent.parent()
            available = max(0, viewport_width - (depth + 1) * TREE_INDENT)
            text_width = metrics.horizontalAdvance(item.text(0))
            if _badge_fits(available, text_width, metrics, receive, send, status):
                item.setToolTip(0, "")
            else:
                item.setToolTip(0, _badge_tooltip(receive, send, status))

    def _on_folder_expanded(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _LIBRARY_ROOT_ROLE):
            self._libraries_expanded = True
            return
        folder = item.data(0, _FOLDER_ROLE)
        if folder is not None:
            self._expanded_folders.add(folder)

    def _on_folder_collapsed(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _LIBRARY_ROOT_ROLE):
            self._libraries_expanded = False
            return
        folder = item.data(0, _FOLDER_ROLE)
        if folder is not None:
            self._expanded_folders.discard(folder)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        if item.data(0, _LIBRARY_ROOT_ROLE) or item.data(0, _FOLDER_ROLE) is not None:
            return
        if item.data(0, _LIBRARY_ROLE):
            name = item.data(0, Qt.ItemDataRole.UserRole)
            if name:
                self.libraryOpenRequested.emit(str(name))
            return
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        if filename:
            self.fileActivated.emit(filename)

    @staticmethod
    def _library_file_name(item) -> str | None:
        if item is None or not item.data(0, _LIBRARY_ROLE):
            return None
        name = item.data(0, Qt.ItemDataRole.UserRole)
        return str(name) if name else None

    @staticmethod
    def _project_folder_path(item) -> str | None:
        """Путь папки проекта (включая '' для корня) или None, если узел не
        папка проекта (в т.ч. библиотека)."""
        if item is None:
            return None
        if item.data(0, _LIBRARY_ROOT_ROLE) or item.data(0, _LIBRARY_ROLE):
            return None
        folder = item.data(0, _FOLDER_ROLE)
        return str(folder) if folder is not None else None

    @staticmethod
    def _project_file_name(item) -> str | None:
        if item is None:
            return None
        if item.data(0, _LIBRARY_ROOT_ROLE) or item.data(0, _LIBRARY_ROLE):
            return None
        if item.data(0, _FOLDER_ROLE) is not None:
            return None
        filename = item.data(0, Qt.ItemDataRole.UserRole)
        return str(filename) if filename else None

    @staticmethod
    def _parent_folder(filename: str) -> str:
        return filename.rsplit("/", 1)[0] if "/" in filename else ""

    def _on_drop_requested(self, source_item, target_item) -> None:
        """Перемещение файла drag & drop: эмитит сигнал, по которому
        MainWindow выполняет фактическое перемещение и перерисовку дерева."""
        if source_item is None or target_item is None:
            return
        if source_item.data(0, _LIBRARY_ROOT_ROLE):
            return  # корень библиотек не перетаскиваем
        library_name = self._library_file_name(source_item)
        if library_name is not None:
            if target_item.data(0, _LIBRARY_ROOT_ROLE) or target_item.data(0, _LIBRARY_ROLE):
                return  # библиотека -> библиотеки: без изменений
            target_folder = self._project_folder_path(target_item)
            if target_folder is None:
                target_filename = self._project_file_name(target_item)
                if target_filename is None:
                    return
                target_folder = self._parent_folder(target_filename)
            self.libraryToProjectRequested.emit(library_name, target_folder)
            return

        filename = self._project_file_name(source_item)
        if filename is None:
            return  # папка проекта / корень / неизвестный узел

        if target_item.data(0, _LIBRARY_ROOT_ROLE) or target_item.data(0, _LIBRARY_ROLE):
            self.fileToLibraryRequested.emit(filename)
            return
        target_folder = self._project_folder_path(target_item)
        if target_folder is None:
            target_filename = self._project_file_name(target_item)
            if target_filename is None:
                return
            target_folder = self._parent_folder(target_filename)
        if target_folder == self._parent_folder(filename):
            return  # уже в этой папке — ничего не делаем
        self.fileMoveRequested.emit(filename, target_folder)

    def _on_context_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        filename = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        folder = item.data(0, _FOLDER_ROLE) if item else None
        is_library_root = bool(item and item.data(0, _LIBRARY_ROOT_ROLE))
        is_library_file = bool(item and item.data(0, _LIBRARY_ROLE))
        if item is not None:
            self.tree.setCurrentItem(item)

        menu = QMenu(self.tree)

        if is_library_root:
            create_action = menu.addAction(app_icon("add"), t("libraries.create"))
            create_action.triggered.connect(self.libraryCreateRequested.emit)
            menu.addSeparator()
            explorer_action = menu.addAction(t("project_tree.open_in_explorer"))
            explorer_action.triggered.connect(
                lambda: self.openInExplorerRequested.emit("library_folder", ""))
            copy_action = menu.addAction(t("project_tree.copy_path"))
            copy_action.triggered.connect(
                lambda: self.copyPathRequested.emit("library_folder", ""))
            menu.exec(self.tree.viewport().mapToGlobal(position))
            return

        if is_library_file:
            name = str(filename) if filename else ""
            open_action = menu.addAction(t("libraries.open"))
            open_action.triggered.connect(
                lambda: self.libraryOpenRequested.emit(name))
            apply_action = menu.addAction(t("libraries.apply"))
            apply_action.triggered.connect(
                lambda: self.libraryApplyRequested.emit(name))
            disable_action = menu.addAction(t("libraries.disable"))
            disable_action.triggered.connect(
                lambda: self.libraryDisableRequested.emit(name))
            rename_action = menu.addAction(t("libraries.rename"))
            rename_action.triggered.connect(
                lambda: self.libraryRenameRequested.emit(name))
            delete_action = menu.addAction(app_icon("delete"), t("libraries.delete"))
            delete_action.triggered.connect(
                lambda: self.libraryDeleteRequested.emit(name))
            menu.addSeparator()
            explorer_action = menu.addAction(t("project_tree.open_in_explorer"))
            explorer_action.triggered.connect(
                lambda: self.openInExplorerRequested.emit("library_file", name))
            copy_action = menu.addAction(t("project_tree.copy_path"))
            copy_action.triggered.connect(
                lambda: self.copyPathRequested.emit("library_file", name))
            menu.exec(self.tree.viewport().mapToGlobal(position))
            return

        # «Добавить» попадает в кликнутую папку; на файле — в папку этого
        # файла (новый файл обычно создают рядом с текущим); на корне и
        # пустом месте — в корень проекта.
        if folder is not None:
            add_target = str(folder)
        elif filename and "/" in filename:
            add_target = filename.rsplit("/", 1)[0]
        else:
            add_target = ""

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
            menu.addSeparator()
            explorer_action = menu.addAction(t("project_tree.open_in_explorer"))
            explorer_action.triggered.connect(
                lambda: self.openInExplorerRequested.emit("project_file", filename))
            copy_action = menu.addAction(t("project_tree.copy_path"))
            copy_action.triggered.connect(
                lambda: self.copyPathRequested.emit("project_file", filename))
        elif folder is not None:
            menu.addAction(t("project_tree.rename")).triggered.connect(
                lambda: self.folderRenameRequested.emit(folder))
            delete_action = menu.addAction(app_icon("delete"), t("project_tree.delete"))
            delete_action.triggered.connect(lambda: self.folderRemoveRequested.emit(folder))
            menu.addSeparator()
            explorer_action = menu.addAction(t("project_tree.open_in_explorer"))
            explorer_action.triggered.connect(
                lambda: self.openInExplorerRequested.emit("project_folder", str(folder)))
            copy_action = menu.addAction(t("project_tree.copy_path"))
            copy_action.triggered.connect(
                lambda: self.copyPathRequested.emit("project_folder", str(folder)))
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
