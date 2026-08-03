from string import Template

# (ключ, подпись) — None в качестве ключа помечает заголовок раздела для UI.
THEME_FIELDS: list[tuple[str | None, str]] = [
    (None, "Общие"),
    ("window_bg", "Фон окна"),
    ("widget_bg", "Фон панелей"),
    ("surface_bg", "Приподнятые поверхности (меню, вкладки, кнопки)"),
    ("deep_bg", "Тёмный фон (границы доков, разделители)"),
    ("text_primary", "Основной текст"),
    ("text_muted", "Приглушённый текст"),
    ("border", "Границы"),
    ("accent", "Акцент (выделение, фокус)"),
    ("hover_bg", "Наведение (тулбар/вкладки/кнопки)"),

    (None, "Тулбар"),
    ("toolbar_bg", "Фон тулбара"),
    ("toolbar_button_bg", "Фон кнопки тулбара"),
    ("toolbar_button_checked_bg", "Фон нажатой кнопки-переключателя"),

    (None, "Доки"),
    ("dock_title_bg", "Фон заголовка дока"),
    ("dock_title_text", "Текст заголовка дока"),
    ("dock_button_hover_bg", "Наведение на кнопки дока"),

    (None, "Кнопки «Запуск» / «Пауза»"),
    ("run_bg", "Запуск"),
    ("run_border", "Запуск — граница"),
    ("run_hover_bg", "Запуск — наведение"),
    ("run_checked_bg", "Запуск активен"),
    ("run_checked_border", "Запуск активен — граница"),
    ("run_checked_hover_bg", "Запуск активен — наведение"),
    ("pause_checked_bg", "Пауза активна"),
    ("pause_checked_border", "Пауза активна — граница"),

    (None, "Редактор кода"),
    ("editor_bg", "Фон"),
    ("editor_text", "Текст"),

    (None, "Консоль"),
    ("console_bg", "Фон"),
    ("console_text", "Текст"),
    ("console_border", "Граница"),

    (None, "Вывод"),
    ("output_bg", "Фон"),
    ("output_text", "Текст"),
    ("output_border", "Граница"),

    (None, "Ввод"),
    ("input_bg", "Фон"),
    ("input_text", "Текст"),

    (None, "Нумерация строк"),
    ("gutter_bg", "Фон"),
    ("gutter_text", "Текст"),
]

DEFAULT_THEME: dict[str, str] = {
    "window_bg": "#191830",
    "widget_bg": "#2B2D30",
    "surface_bg": "#232538",
    "deep_bg": "#15141F",
    "text_primary": "#C9CDD6",
    "text_muted": "#8E92A1",
    "border": "#3A3D52",
    "accent": "#6C77F5",
    "hover_bg": "#2B2D45",
    "toolbar_bg": "#151719",
    "toolbar_button_bg": "#222B22",
    "toolbar_button_checked_bg": "#648064",
    "dock_title_bg": "#363B40",
    "dock_title_text": "#FFFFFF",
    "dock_button_hover_bg": "#24282C",
    "run_bg": "#3C8C4A",
    "run_border": "#2E6B38",
    "run_hover_bg": "#46A356",
    "run_checked_bg": "#C0392B",
    "run_checked_border": "#96281B",
    "run_checked_hover_bg": "#D9483A",
    "pause_checked_bg": "#C79A3C",
    "pause_checked_border": "#9C7A2E",
    "editor_bg": "#24282C",
    "editor_text": "#C9CDD6",
    "console_bg": "#141414",
    "console_text": "#8ED18E",
    "console_border": "#141414",
    "output_bg": "#15141F",
    "output_text": "#7FB4E0",
    "output_border": "#2E3B4A",
    "input_bg": "#1B1A2E",
    "input_text": "#C9CDD6",
    "gutter_bg": "#1B1E28",
    "gutter_text": "#6C7086",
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
    font-family: "Segoe UI", sans-serif;
    font-size: 10pt;
}

/* ---- Тулбар ---- */
QToolBar {
    background: $toolbar_bg;
    border: none;
    border-bottom: 1px solid $border;
    spacing: 4px;
    padding: 4px;
}

QToolBar QToolButton {
    background: $toolbar_button_bg;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 4px 8px;
    color: $text_primary;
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

QTabBar::tab:selected {
    background: $widget_bg;
    color: $text_primary;
    border-color: $accent;
}

QTabBar::tab:hover {
    background: $hover_bg;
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
    font-family: Consolas, "Courier New", monospace;
    font-size: 11pt;
    border: 1px solid $border;
}

#InputDock_table {
    background: $input_bg;
    color: $input_text;
    border: 1px solid $border;
    gridline-color: $border;
}

#OutputDock_table {
    background: $output_bg;
    color: $output_text;
    border: 1px solid $output_border;
    gridline-color: $output_border;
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
    font-family: Consolas, "Courier New", monospace;
    border: 1px solid $console_border;
}

#OutputDock_output {
    background: $output_bg;
    color: $output_text;
    font-family: Consolas, "Courier New", monospace;
    border: 1px solid $output_border;
}

#InputDock_input {
    background: $input_bg;
    color: $input_text;
    font-family: Consolas, "Courier New", monospace;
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
    return _QSS_TEMPLATE.safe_substitute(merged)
