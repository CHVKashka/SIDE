"""Журнал изменений (changelog) StormworksIDE.

Данные для окна «Что нового», которое показывается один раз после
обновления программы. Каждая версия описана двумя списками строк:
``ru`` и ``en``. Порядок версий — от новой к старой (см. :func:`versions`).

Модуль не зависит от Qt и локалей: тексты хранятся прямо здесь, чтобы
история изменений была доступна даже без запущенного интерфейса.
"""

from __future__ import annotations

CHANGELOG: dict[str, dict[str, list[str]]] = {
    "1.4.0": {
        "ru": [
            "Минификатор Lua: новый «бережный» режим — переименовывает только локальные имена и параметры, не затрагивая глобалы и поля таблиц.",
            "Минификатор Lua: короткие имена распределяются по частоте использования, удаляются лишние скобки по приоритетам Lua, `0.4` сокращается до `.4`, добавлены алиасы библиотек и их членов; поля таблиц больше не переименовываются.",
            "В списке режимов сжатия теперь шесть вариантов: лёгкий, бережный и сильный — каждый с переносами строк или в одну строку.",
            "Симулятор: `output.setNumber(..., nil)` записывает 0, как в Stormworks, и больше не роняет скрипт.",
            "Редактор: исправлено закрытие вкладок крестиком и добавлена подсветка всех вхождений слова под курсором.",
            "Консоль: настройка «Очищать при перезапуске» очищает все вкладки при старте симуляции; поле лимита строк перенесено правее неё.",
        ],
        "en": [
            "Lua minifier: new \"conservative\" mode renames only local names and parameters, leaving globals and table fields untouched.",
            "Lua minifier: short names are assigned by usage frequency, redundant parentheses are removed by Lua precedence, `0.4` is shortened to `.4`, and library/member aliases were added; table fields are no longer renamed.",
            "The minify mode list now has six options: light, conservative and hard — each with line breaks or single line.",
            "Simulator: `output.setNumber(..., nil)` writes 0 like Stormworks does and no longer crashes the script.",
            "Editor: fixed closing tabs with the close button and added highlighting of all occurrences of the word under the cursor.",
            "Console: the \"Clear on restart\" setting clears all tabs when the simulation starts; the line limit spin box was moved to its right.",
        ],
    },
    "1.3.0": {
        "ru": [
            "Настройки перенесены во вкладку «Файл» и теперь открываются в отдельном окне.",
            "Горячие клавиши в стиле VS Code: сохранение, поиск, запуск и остановка симуляции, переключение вкладок и другие действия.",
            "Настраиваемые сочетания клавиш — горячие клавиши можно переназначить под себя в настройках.",
            "Окно «Что нового» с журналом изменений показывается при первом запуске после обновления.",
            "Вкладка «Библиотеки» удалена: библиотеки теперь отображаются зелёной папкой прямо в дереве проекта.",
            "Перетаскивание файлов (drag-and-drop) между папками проекта и библиотеками.",
            "В контекстном меню файлов появились пункты «Открыть в проводнике» и «Копировать путь».",
        ],
        "en": [
            "Settings moved to the File tab and now open in a separate window.",
            "VS Code-style hotkeys: save, search, run and stop the simulation, switch tabs and more.",
            "Configurable shortcuts — hotkeys can be reassigned to your liking in settings.",
            "A \"What's new\" changelog dialog is shown on the first launch after an update.",
            "The Libraries tab has been removed: libraries are now shown as a green folder right in the project tree.",
            "Drag and drop files to move them between project folders and libraries.",
            "New context menu items for files: \"Open in Explorer\" and \"Copy path\".",
        ],
    },
    "1.2.0": {
        "ru": [
            "Единое всплывающее меню настроек: язык интерфейса, внешний вид, подсветка синтаксиса и проверка обновлений собраны в одном месте.",
            "Кнопка настроек в тулбаре теперь открывает всплывающее меню вместо отдельных пунктов.",
        ],
        "en": [
            "Unified settings pop-up menu: interface language, appearance, syntax highlighting and update check are gathered in one place.",
            "The toolbar settings button now opens a pop-up menu instead of separate items.",
        ],
    },
    "1.1.1": {
        "ru": [
            "Исправлен репозиторий проверки обновлений — теперь обновления загружаются из CHVKashka/SIDE.",
            "Версия 1.1.1: исправление доставки обновлений.",
        ],
        "en": [
            "Fixed the update repository — updates are now downloaded from CHVKashka/SIDE.",
            "Version 1.1.1: update delivery fix.",
        ],
    },
    "1.1.0": {
        "ru": [
            "Панель монитора: превью экрана микроконтроллера.",
            "Несколько доков монитора одновременно.",
            "Очередь onDraw для нескольких мониторов: каждый экран получает собственный вызов отрисовки.",
            "Сохранение настроек тачскрина для каждого монитора отдельно.",
        ],
        "en": [
            "Monitor panel: a live preview of the microcontroller screen.",
            "Multiple monitor docks at the same time.",
            "Multi-monitor onDraw queue: each screen gets its own draw call.",
            "Per-monitor touchscreen settings persistence.",
        ],
    },
    "1.0.0": {
        "ru": [
            "Первый выпуск StormworksIDE.",
            "Встроенный updater: проверка и установка обновлений.",
            "Бейдж версии в тулбаре.",
            "Вкладки в консоли (Terminal и другие).",
            "Улучшения дерева проекта.",
        ],
        "en": [
            "Initial release of StormworksIDE.",
            "Built-in updater: check for and install updates.",
            "Version badge in the toolbar.",
            "Console tabs (Terminal and others).",
            "Project tree improvements.",
        ],
    },
}


def _normalize_language(language: str | None) -> str:
    """Привести код языка к виду ``ru``/``en`` (``en_US`` -> ``en``)."""
    if not language:
        return "ru"
    code = str(language).strip().replace("-", "_").split("_")[0].lower()
    return code or "ru"


def versions() -> list[str]:
    """Список версий из журнала изменений — от новой к старой."""
    return list(CHANGELOG.keys())


def changes_for(version: str, language: str = "ru") -> list[str]:
    """Список изменений для версии ``version`` на языке ``language``.

    Если перевод для языка отсутствует, используется русский текст.
    Для неизвестной версии возвращается пустой список. Возвращается
    копия списка, поэтому изменение результата не портит ``CHANGELOG``.
    """
    entry = CHANGELOG.get((version or "").strip())
    if entry is None:
        return []
    language = _normalize_language(language)
    lines = entry.get(language)
    if not lines:
        lines = entry.get("ru")
    return list(lines) if lines else []


def changes_between(
    old_version: str | None,
    new_version: str,
    language: str = "ru",
) -> list[tuple[str, list[str]]]:
    """Изменения, появившиеся между ``old_version`` и ``new_version``.

    Возвращаются версии строго новее ``old_version`` и не новее
    ``new_version``, от новой к старой. Если ``old_version`` не задана
    (``None`` или пустая строка), показывается только ``new_version``.
    Неизвестные версии (а также равные или более старые ``new_version``)
    дают пустой список.
    """
    ordered = versions()
    new = (new_version or "").strip()
    if new not in CHANGELOG:
        return []

    old = (old_version or "").strip() if old_version is not None else ""
    if not old:
        return [(new, changes_for(new, language))]
    if old not in CHANGELOG:
        return []

    new_index = ordered.index(new)
    old_index = ordered.index(old)
    if new_index >= old_index:
        # Та же версия или откат на более старую — новых изменений нет.
        return []

    result: list[tuple[str, list[str]]] = []
    for version in ordered[new_index:old_index]:
        lines = changes_for(version, language)
        if lines:
            result.append((version, lines))
    return result
