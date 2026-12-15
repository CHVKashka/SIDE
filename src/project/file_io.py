"""Запись текстовых файлов проекта с повтором при кратковременной блокировке.

Вынесено в отдельный модуль без Qt/i18n, чтобы им мог пользоваться
elevated-помощник записи (src/tools/elevated_write.py), запускаемый через UAC.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# Запись файлов проекта может кратковременно блокироваться OneDrive или
# антивирусом (PermissionError на открытии файла). Несколько повторных попыток
# с небольшой паузой обычно снимают такую блокировку; постоянные ошибки прав
# доступа пробрасываются наружу.
WRITE_RETRY_ATTEMPTS = 5
WRITE_RETRY_DELAY_SECONDS = 0.1


def write_text_with_retry(path: Path, text: str) -> None:
    """Пишет текст, повторяя попытку при PermissionError.

    После исчерпания попыток пробует записать временный файл рядом и заменить
    цель через os.replace — помогает, если цель занята другим процессом, но
    папка доступна для записи. Постоянные ошибки прав доступа пробрасываются.
    """
    last_error: PermissionError | None = None
    for attempt in range(WRITE_RETRY_ATTEMPTS):
        try:
            path.write_text(text, encoding="utf-8")
            return
        except PermissionError as error:
            last_error = error
            if attempt < WRITE_RETRY_ATTEMPTS - 1:
                time.sleep(WRITE_RETRY_DELAY_SECONDS)
    temp = path.with_name(f".{path.name}.tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
        return
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise last_error
