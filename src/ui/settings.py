from pathlib import Path

from PyQt6.QtCore import QSettings

SETTINGS_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "settings.ini"
SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_settings() -> QSettings:
    """Единое хранилище настроек приложения (config/settings.ini).

    Каждый док хранит свои значения в собственной секции — по его
    `objectName()`, — так что настройки не пересекаются между модулями.
    """
    return QSettings(str(SETTINGS_PATH), QSettings.Format.IniFormat)
