"""Версия приложения и координаты его GitHub-репозитория.

Единый источник истины для бейджа версии в тулбаре и проверки обновлений.
При выпуске новой версии поменяйте `APP_VERSION` здесь и `AppVersion` в
`installer/StormworksIDE.iss` (совпадение проверяется тестом).
"""

APP_VERSION = "1.1.1"

# Репозиторий, откуда программа проверяет и скачивает обновления.
GITHUB_REPOSITORY = "CHVKashka/SIDE"
GITHUB_URL = f"https://github.com/{GITHUB_REPOSITORY}"
