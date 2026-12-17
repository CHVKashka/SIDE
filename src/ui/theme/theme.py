from string import Template

from src.ui.app_icons import icon_url
from src.ui.fonts import DEFAULT_CODE_FONT_FAMILY, DEFAULT_UI_FONT_FAMILY

# Отдельно от THEME_FIELDS — это не цвета, а названия шрифтов, редактируются
# выпадающим списком, а не цветовым пикером (см. ThemeSettingsDialog).
# Второй элемент кортежа — ключ перевода для `t()`.
FONT_FIELDS: list[tuple[str, str]] = [
    ("ui_font_family", "theme.font.ui"),
    ("code_font_family", "theme.font.code"),
]

# (ключ, подпись) — None в качестве ключа помечает заголовок раздела для UI.
# Второй элемент кортежа — ключ перевода для `t()`.
THEME_FIELDS: list[tuple[str | None, str]] = [
    (None, "theme.header.general"),
    ("window_bg", "theme.window_bg"),
    ("widget_bg", "theme.widget_bg"),
    ("surface_bg", "theme.surface_bg"),
    ("deep_bg", "theme.deep_bg"),
    ("text_primary", "theme.text_primary"),
    ("text_muted", "theme.text_muted"),
    ("border", "theme.border"),
    ("accent", "theme.accent"),
    ("hover_bg", "theme.hover_bg"),

    (None, "theme.header.toolbar"),
    ("toolbar_bg", "theme.toolbar_bg"),
    ("toolbar_button_bg", "theme.toolbar_button_bg"),
    ("toolbar_button_checked_bg", "theme.toolbar_button_checked_bg"),
    ("toolbar_speed_bg", "theme.toolbar_speed_bg"),
    ("close_button_hover_bg", "theme.close_button_hover_bg"),

    (None, "theme.header.docks"),
    ("dock_title_bg", "theme.dock_title_bg"),
    ("dock_title_text", "theme.dock_title_text"),
    ("dock_button_hover_bg", "theme.dock_button_hover_bg"),

    (None, "theme.header.run"),
    ("run_bg", "theme.run_bg"),
    ("run_border", "theme.run_border"),
    ("run_hover_bg", "theme.run_hover_bg"),
    ("run_checked_bg", "theme.run_checked_bg"),
    ("run_checked_border", "theme.run_checked_border"),
    ("run_checked_hover_bg", "theme.run_checked_hover_bg"),
    ("pause_checked_bg", "theme.pause_checked_bg"),
    ("pause_checked_border", "theme.pause_checked_border"),

    (None, "theme.header.editor"),
    ("editor_bg", "theme.editor_bg"),
    ("editor_text", "theme.editor_text"),

    (None, "theme.header.console"),
    ("console_bg", "theme.console_bg"),
    ("console_text", "theme.console_text"),
    ("console_error_text", "theme.console_error_text"),
    ("console_pause_text", "theme.console_pause_text"),
    ("console_border", "theme.console_border"),

    (None, "theme.header.output"),
    ("output_bg", "theme.output_bg"),
    ("output_text", "theme.output_text"),
    ("output_border", "theme.output_border"),

    (None, "theme.header.input"),
    ("input_bg", "theme.input_bg"),
    ("input_text", "theme.input_text"),
    ("input_card_bg", "theme.input_card_bg"),
    ("input_card_border", "theme.input_card_border"),
    ("input_settings_bg", "theme.input_settings_bg"),
    ("input_signal_active_bg", "theme.input_signal_active_bg"),

    (None, "theme.header.gutter"),
    ("gutter_bg", "theme.gutter_bg"),
    ("gutter_text", "theme.gutter_text"),
]

# Заводская тема — PyCharm Darcula.
DEFAULT_THEME: dict[str, str] = {
    "window_bg": "#2B2B2B",
    "widget_bg": "#3C3F41",
    "surface_bg": "#45494A",
    "deep_bg": "#212121",
    "text_primary": "#A9B7C6",
    "text_muted": "#808080",
    "border": "#323232",
    "accent": "#3592C4",
    "hover_bg": "#4C5052",
    "toolbar_bg": "#3C3F41",
    "toolbar_button_bg": "#3C3F41",
    "toolbar_button_checked_bg": "#214283",
    "toolbar_speed_bg": "#333637",
    "close_button_hover_bg": "#E81123",
    "dock_title_bg": "#3C3F41",
    "dock_title_text": "#A9B7C6",
    "dock_button_hover_bg": "#4C5052",
    "run_bg": "#499C54",
    "run_border": "#3B7F3F",
    "run_hover_bg": "#57B15F",
    "run_checked_bg": "#C75450",
    "run_checked_border": "#9E4640",
    "run_checked_hover_bg": "#D66661",
    "pause_checked_bg": "#FF9800",
    "pause_checked_border": "#C77700",
    "editor_bg": "#2B2B2B",
    "editor_text": "#A9B7C6",
    "console_bg": "#1A1A1A",
    "console_text": "#FFFFFF",
    "console_error_text": "#FF5555",
    "console_pause_text": "#FF671D",
    "console_border": "#323232",
    "output_bg": "#2B2B2B",
    "output_text": "#6897BB",
    "output_border": "#323232",
    "input_bg": "#2B2B2B",
    "input_text": "#A9B7C6",
    "input_card_bg": "#3F4244",
    "input_card_border": "#56595A",
    "input_settings_bg": "#55585A",
    "input_signal_active_bg": "#2E7D4F",
    "gutter_bg": "#313335",
    "gutter_text": "#606366",
    "ui_font_family": DEFAULT_UI_FONT_FAMILY,
    "code_font_family": DEFAULT_CODE_FONT_FAMILY,
}

# Qt style sheet использует фигурные скобки, поэтому шаблон подставляется
# через string.Template (синтаксис $key), а не str.format.
_QSS_TEMPLATE = Template("""
QMainWindow {
    background: $window_bg;
}

QWidget {
    background: $widget_bg;
    color: $text_muted;
    font-family: "$ui_font_family", "Segoe UI", sans-serif;
    font-size: 10pt;
}

/* ---- Тулбар ---- */
QToolBar {
    background: $toolbar_bg;
    border: none;
    border-bottom: 1px solid $border;
    spacing: 4px;
    padding: 0px 4px;
}

QToolBar QToolButton {
    background: $toolbar_button_bg;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0px 8px;
    color: $text_primary;
}

/* Кнопки-квадраты (только иконка, без текста) — этот паддинг рассчитан на
   текстовые вкладки ("Вид"/"Справка"/раскрытая "Файл"), а не на них: те же
   горизонтальные 8px с каждой стороны внутри фиксированных 30x30
   (MainWindow._TOOLBAR_ICON_BUTTON_SIZE) оставляли под иконку куда меньше
   места по ширине, чем по высоте — отсюда и "сплющенный" вид. */
#fileButton, #runOptionsButton, #settingsButton, #runButton, #pauseButton,
#minimizeButton, #maximizeButton, #closeButton {
    padding: 0px;
}

QToolBar QToolButton:hover {
    background: $hover_bg;
    border: 1px solid $border;
}

QToolBar QToolButton:checked {
    background: $toolbar_button_checked_bg;
    border: 1px solid $accent;
    color: #ffffff;
}

/* ---- Меню "Файл"/"Вид" в тулбаре ---- */
QToolBar QToolButton::menu-indicator {
    width: 0px;
}

/* ---- Счётчик TPS (тиков в секунду) ---- */
#speedBadge {
    background: $toolbar_speed_bg;
    border-radius: 10px;
}

/* ---- Запуск/пауза — единый скруглённый блок (как счётчик TPS) ---- */
#runPauseBadge {
    background: $toolbar_speed_bg;
    border-radius: 6px;
}

/* ---- Единый бейдж версии и кнопки обновления (слева от счётчика TPS) ---- */
#versionUpdateBadge {
    background: #3C3F41;
    border-radius: 6px;
}

#versionBadge {
    background: transparent;
    color: $text_primary;
    border-radius: 0px;
}

#updateButton {
    background: #4897FF;
    color: #FFFFFF;
    border: none;
    border-top-left-radius: 6px;
    border-bottom-left-radius: 6px;
    border-top-right-radius: 0px;
    border-bottom-right-radius: 0px;
    padding: 0px 8px;
    font-size: 8pt;
}

#updateButton:hover {
    background: #5AA6FF;
}

#updateButton:disabled {
    background: #3B6FB5;
    color: #D6E4FF;
}

/* ---- Кнопки управления окном ---- */
#titleBarDragHandle {
    background: $toolbar_bg;
}

#closeButton:hover {
    background: $close_button_hover_bg;
    border-color: $close_button_hover_bg;
}

QMenu {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    padding: 2px;
}

QMenu::item {
    padding: 4px 20px;
    border-radius: 3px;
}

QMenu::item:selected {
    background: $accent;
    color: #ffffff;
}

QMenu::separator {
    height: 1px;
    background: $border;
    margin: 4px 6px;
}

/* ---- Кнопки запуска ---- */
#runButton {
    background: $run_bg;
    border: 1px solid $run_border;
    color: #ffffff;
    font-weight: bold;
}

#runButton:hover {
    background: $run_hover_bg;
}

#runButton:checked {
    background: $run_checked_bg;
    border: 1px solid $run_checked_border;
}

#runButton:checked:hover {
    background: $run_checked_hover_bg;
}

#pauseButton:checked {
    background: $pause_checked_bg;
    border: 1px solid $pause_checked_border;
    color: #ffffff;
}

/* ---- Доки ---- */
QDockWidget {
    titlebar-close-icon: none;
    titlebar-normal-icon: none;
    border: 1px solid $deep_bg;
}

QDockWidget::title {
    background: $dock_title_bg;
    padding: 6px 8px;
    border-bottom: 1px solid $border;
    color: $dock_title_text;
    font-weight: bold;
}

QDockWidget::close-button,
QDockWidget::float-button {
    background: transparent;
    border: none;
    padding: 2px;
}

QDockWidget::close-button:hover,
QDockWidget::float-button:hover {
    background: $dock_button_hover_bg;
    border-radius: 3px;
}

QMainWindow::separator {
    background: $deep_bg;
    width: 4px;
    height: 4px;
}

QMainWindow::separator:hover {
    background: $accent;
}

/* ---- Вкладки (tabify) ---- */
QTabBar::tab {
    background: $surface_bg;
    color: $text_muted;
    padding: 6px 12px;
    border: 1px solid $border;
    border-bottom: none;
}

/* Вкладки открытых файлов (FileTabs) — с крестиком закрытия ПОСЛЕ названия
   (см. FileTabs.tabInserted); правый паддинг уменьшен под поле крестика. */
FileTabs::tab {
    padding: 6px 4px 6px 12px;
}

QTabBar::tab:selected {
    background: $widget_bg;
    color: $text_primary;
    border-color: $accent;
}

QTabBar::tab:hover {
    background: $hover_bg;
}

QTabBar::close-button {
    image: url($close_icon);
    subcontrol-position: right;
    subcontrol-origin: padding;
    width: 16px;
    height: 16px;
    margin: 2px;
}

QTabBar::close-button:hover {
    background: $hover_bg;
    border-radius: 3px;
}

/* ---- Часто используемые виджеты содержимого ---- */
QPlainTextEdit, QTextEdit, QTreeWidget, QListWidget {
    background: $deep_bg;
    color: $text_primary;
    border: 1px solid $border;
    selection-background-color: $accent;
    selection-color: #ffffff;
}

QTreeWidget::item:hover, QListWidget::item:hover {
    background: $surface_bg;
}

QTreeWidget::item:selected, QListWidget::item:selected {
    background: $accent;
    color: #ffffff;
}

QTableWidget {
    background: $deep_bg;
    color: $text_primary;
    border: 1px solid $border;
    gridline-color: $border;
    selection-background-color: $accent;
    selection-color: #ffffff;
}

QHeaderView::section {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    padding: 4px;
}

/* ---- Индивидуальные настройки текстовых полей по модулям ---- */
#EditorDock_editor {
    background: $editor_bg;
    color: $editor_text;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    font-size: 11pt;
    border: 1px solid $border;
}

#CodeEditor_search_bar {
    background: $toolbar_bg;
    border: 1px solid $border;
    border-radius: 4px;
}

#EditorDock_char_count {
    background: transparent;
    color: $text_primary;
}

#EditorDock_char_count[overLimit="true"] {
    color: $console_error_text;
    font-weight: bold;
}

/* ---- Ввод: вкладки с карточками источников ---- */
QScrollArea {
    background: $input_bg;
    border: 1px solid $border;
}

#InputDock_scroll_container {
    background: $input_bg;
}

#InputDock_number_card, #InputDock_bool_card {
    background: $input_card_bg;
    border: 1px solid $input_card_border;
    border-radius: 8px;
}

#InputDock_number_settings_panel, #InputDock_bool_settings_panel {
    background: $input_settings_bg;
    border: none;
    border-top: 1px solid $input_card_border;
    border-bottom-left-radius: 8px;
    border-bottom-right-radius: 8px;
}

#InputDock_channel_badge {
    background: #5E5E5E;
    color: $text_primary;
    border: 1px solid $input_card_border;
    border-radius: 6px;
    font-weight: bold;
}

#InputDock_name_badge, #OutputDock_name_badge {
    background: $deep_bg;
    border: 1px solid $input_card_border;
    border-radius: 14px;
}

#InputDock_name_badge_edit, #OutputDock_name_badge_edit {
    background: transparent;
    border: none;
    color: $text_primary;
}

#InputDock_value_label {
    color: $input_text;
    font-family: "$ui_font_family", "Segoe UI", sans-serif;
    font-size: 10pt;
    font-weight: bold;
    background: transparent;
}

#InputDock_settings_button {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 4px;
    font-size: 12pt;
}

#InputDock_settings_button:hover {
    background: $hover_bg;
    border-color: $accent;
}

#InputDock_settings_button:checked {
    background: $hover_bg;
    border-color: $accent;
}

#InputDock_delete_button {
    background: $run_checked_bg;
    border: 1px solid $run_checked_border;
    color: #ffffff;
    border-radius: 4px;
    font-size: 12pt;
}

#InputDock_delete_button:hover {
    background: $run_checked_hover_bg;
}

#InputDock_delete_button:disabled {
    background: $surface_bg;
    border: 1px solid $border;
    color: $text_muted;
}

#InputDock_signal_button {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 6px;
    font-weight: bold;
}

#InputDock_signal_button:hover {
    background: $hover_bg;
    border-color: $accent;
}

#InputDock_signal_button[active="true"] {
    background: $input_signal_active_bg;
    color: #ffffff;
    border-color: $input_card_border;
}

#InputDock_add_button {
    background: $accent;
    color: #ffffff;
    border: 1px solid $accent;
    border-radius: 4px;
    font-weight: bold;
}

#InputDock_add_button:hover {
    background: $hover_bg;
    border-color: $accent;
}

#InputDock_add_button:disabled {
    background: $surface_bg;
    color: $text_muted;
    border: 1px solid $border;
}

#OutputDock_scroll_container {
    background: $input_bg;
}

#OutputDock_number_card, #OutputDock_bool_card {
    background: $input_card_bg;
    border: 1px solid $input_card_border;
    border-radius: 8px;
}

#OutputDock_channel_name_label {
    color: $text_muted;
    background: transparent;
    font-size: 9pt;
}

#OutputDock_output_value_label {
    color: $output_text;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    font-size: 10pt;
    font-weight: bold;
    background: transparent;
}

/* ---- Панель мониторов ---- */
#MonitorPanel_scroll, #MonitorPanel_scroll_container {
    background: $input_bg;
    border: 1px solid $border;
}

#MonitorPanel_row {
    background: $input_card_bg;
    border: 1px solid $input_card_border;
    border-radius: 8px;
}

#MonitorPanel_row_name {
    color: $text_primary;
    font-weight: bold;
    background: transparent;
}

#MonitorPanel_row_resolution {
    color: $text_muted;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    font-size: 9pt;
    background: transparent;
}

#MonitorPanel_add_monitor_button {
    background: $accent;
    color: #ffffff;
    border: 1px solid $accent;
    border-radius: 4px;
    font-weight: bold;
    padding: 4px 10px;
}

#MonitorPanel_add_monitor_button:hover {
    background: $hover_bg;
    border-color: $accent;
}

#MonitorPanel_add_monitor_button:pressed {
    background: $accent;
}

#MonitorPanel_settings_button {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 4px;
    padding: 0px;
}

#MonitorPanel_settings_button:hover {
    background: $hover_bg;
    border-color: $accent;
}

#MonitorPanel_delete_button {
    background: $run_checked_bg;
    border: 1px solid $run_checked_border;
    color: #ffffff;
    border-radius: 4px;
    padding: 0px;
}

#MonitorPanel_delete_button:hover {
    background: $run_checked_hover_bg;
    border-color: $run_checked_border;
}

QSlider::groove:horizontal {
    height: 4px;
    background: $border;
    border-radius: 2px;
}

QSlider::handle:horizontal {
    width: 14px;
    height: 14px;
    background: $accent;
    border-radius: 7px;
    margin: -5px 0;
}

QSlider::handle:horizontal:hover {
    background: $hover_bg;
}

QDoubleSpinBox, QKeySequenceEdit {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 4px;
    padding: 2px 4px;
    selection-background-color: $accent;
    selection-color: #ffffff;
}

QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
    width: 18px;
    background: $surface_bg;
    border: 1px solid $border;
}

QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    border-left: none;
    border-bottom: none;
    border-top-right-radius: 4px;
}

QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    border-left: none;
    border-top: none;
    border-bottom-right-radius: 4px;
}

QDoubleSpinBox::up-button:hover, QDoubleSpinBox::down-button:hover {
    background: $hover_bg;
    border-color: $accent;
}

QDoubleSpinBox::up-arrow, QDoubleSpinBox::down-arrow {
    width: 8px;
    height: 8px;
}

QDoubleSpinBox:disabled, QKeySequenceEdit:disabled {
    color: $text_muted;
}

/* ---- Гуттер (нумерация строк) редактора кода ---- */
LineNumberArea {
    qproperty-backgroundColor: $gutter_bg;
    qproperty-borderColor: $border;
    qproperty-textColor: $gutter_text;
    qproperty-currentTextColor: $text_primary;
}

#LogDock_console {
    background: $console_bg;
    color: $console_text;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    border: 1px solid $console_border;
}

#OutputDock_output {
    background: $output_bg;
    color: $output_text;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    border: 1px solid $output_border;
}

#InputDock_input {
    background: $input_bg;
    color: $input_text;
    font-family: "$code_font_family", Consolas, "Courier New", monospace;
    border: 1px solid $border;
}

QLabel {
    background: transparent;
    color: $text_muted;
}

QPushButton {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 4px;
    padding: 4px 10px;
}

QPushButton:hover {
    background: $hover_bg;
    border-color: $accent;
}

QPushButton:pressed {
    background: $accent;
    color: #ffffff;
}

QComboBox {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    border-radius: 4px;
    padding: 4px 8px;
}

QComboBox:hover {
    border-color: $accent;
}

QComboBox QAbstractItemView {
    background: $surface_bg;
    color: $text_primary;
    border: 1px solid $border;
    selection-background-color: $accent;
    selection-color: #ffffff;
}

QScrollBar:vertical, QScrollBar:horizontal {
    background: $window_bg;
    border: none;
}

QScrollBar::handle {
    background: $border;
    border-radius: 4px;
}

QScrollBar::handle:hover {
    background: $accent;
}
""")


def render_qss(theme: dict[str, str]) -> str:
    """Генерирует QSS из JSON-темы. Отсутствующие ключи подставляются из DEFAULT_THEME."""
    merged = {**DEFAULT_THEME, **theme}
    merged["close_icon"] = icon_url("close")
    return _QSS_TEMPLATE.safe_substitute(merged)
