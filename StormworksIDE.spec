# -*- mode: python ; coding: utf-8 -*-
"""Сборка StormworksIDE в dist/StormworksIDE (onedir: exe + папка _internal).

Запуск из корня репозитория:
    .venv\\Scripts\\python.exe -m PyInstaller StormworksIDE.spec --noconfirm

Все якоря путей в приложении __file__-относительные (locales, themes,
libraries, config, src/map_tiles, src/assets, src/fonts, src/icons, иконка
в корне). У собранного exe `__file__` указывает внутрь папки `_internal`,
поэтому данные кладутся в бандл С ТОЙ ЖЕ структурой, что в репозитории, —
и все пути разрешаются без правок кода.

config/settings.ini в бандл не кладётся: настройки — состояние пользователя,
а src/ui/settings.py сам создаёт папку при первом запуске.
"""

datas = [
    ("locales", "locales"),
    ("themes", "themes"),
    ("libraries", "libraries"),          # стартовые библиотеки; дальше — пользовательские
    ("src/map_tiles", "src/map_tiles"),  # геометрия тайлов для экрана карты (~96 МБ)
    ("src/assets", "src/assets"),        # world_layout.json
    ("src/fonts", "src/fonts"),
    ("src/icons", "src/icons"),
    ("Stormworks_IDE.ico", "."),         # иконка окна (main.py / main_window.py)
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # lupa выбирает Lua-движок динамическим импортом из __init__ —
        # статический анализ PyInstaller эти модули не видит.
        "lupa.lua51", "lupa.lua52", "lupa.lua53", "lupa.lua54",
        "lupa.lua55", "lupa.luajit20", "lupa.luajit21",
        # Приложение не импортирует QtSvg напрямую, но SVG-иконки
        # (src/icons/*.svg через QIcon и QSS) рендерит плагин iconengines,
        # которому нужна Qt6Svg.dll.
        "PyQt6.QtSvg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="StormworksIDE",
    debug=False,
    bootloader_strip_signatures=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="Stormworks_IDE.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="StormworksIDE",
)
