"""Проверка обновлений StormworksIDE на GitHub и загрузка установщика.

Использует только стандартную библиотеку (urllib) — сетевые вызовы
выполняются в фоновом потоке из `MainWindow`, чтобы не подвешивать UI.
Ожидается GitHub Release с тегом-версией (`v1.2.0`) и прикреплённым
установщиком `StormworksIDE_Setup.exe`; если ассета нет, кнопка
«Обновить» откроет страницу релиза в браузере.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from src.version import APP_VERSION, GITHUB_REPOSITORY, GITHUB_URL

RELEASE_API_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
RELEASES_PAGE_URL = f"{GITHUB_URL}/releases/latest"
INSTALLER_ASSET_NAME = "StormworksIDE_Setup.exe"
REQUEST_TIMEOUT_SECONDS = 10
DOWNLOAD_TIMEOUT_SECONDS = 60
USER_AGENT = f"StormworksIDE/{APP_VERSION}"


class UpdateError(RuntimeError):
    """Не удалось проверить наличие обновления или скачать установщик."""


@dataclass(frozen=True)
class UpdateInfo:
    """Данные о доступном обновлении из GitHub Release."""

    version: str
    tag_name: str
    download_url: str | None
    release_url: str
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...] | None:
    """Числовая часть версии: «v1.2.3» -> (1, 2, 3); None — не распознано."""
    match = re.search(r"(\d+(?:\.\d+)*)", text.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _format_version(tag_name: str) -> str:
    """Версия без ведущих `v`/`V`: «v1.2.0» -> «1.2.0»."""
    parts = parse_version(tag_name)
    if parts is None:
        return tag_name.strip()
    return ".".join(str(part) for part in parts)


def is_newer_version(remote: str, current: str = APP_VERSION) -> bool:
    """Строго ли новее версия `remote` версии `current` (сравнение по числам)."""
    remote_parts = parse_version(remote)
    current_parts = parse_version(current)
    if remote_parts is None or current_parts is None:
        return False
    length = max(len(remote_parts), len(current_parts))
    remote_parts += (0,) * (length - len(remote_parts))
    current_parts += (0,) * (length - len(current_parts))
    return remote_parts > current_parts


def check_for_update(
    current_version: str = APP_VERSION,
    *,
    timeout: float = REQUEST_TIMEOUT_SECONDS,
    opener=urllib.request.urlopen,
) -> UpdateInfo | None:
    """Возвращает описание нового релиза или None, если обновления нет.

    Любая сетевая/форматная проблема поднимает `UpdateError` — вызывающий
    код при проверке на старте молча её игнорирует.
    """
    request = urllib.request.Request(
        RELEASE_API_URL,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with opener(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError) as error:
        raise UpdateError(str(error)) from error
    if not isinstance(payload, dict):
        raise UpdateError("unexpected GitHub response")

    tag_name = str(payload.get("tag_name") or "").strip()
    if not tag_name:
        raise UpdateError("release has no tag_name")
    if not is_newer_version(tag_name, current_version):
        return None

    download_url = None
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        if asset.get("name") == INSTALLER_ASSET_NAME:
            url = asset.get("browser_download_url")
            if url:
                download_url = str(url)
                break

    return UpdateInfo(
        version=_format_version(tag_name),
        tag_name=tag_name,
        download_url=download_url,
        release_url=str(payload.get("html_url") or RELEASES_PAGE_URL),
        notes=str(payload.get("body") or ""),
    )


def download_installer(
    info: UpdateInfo,
    destination: Path | None = None,
    *,
    timeout: float = DOWNLOAD_TIMEOUT_SECONDS,
    opener=urllib.request.urlopen,
) -> Path:
    """Скачивает установщик обновления во временный файл и возвращает путь."""
    if not info.download_url:
        raise UpdateError("release has no installer asset")
    target = destination or (
        Path(tempfile.gettempdir()) / f"StormworksIDE_Setup_{info.version}.exe"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(info.download_url, headers={"User-Agent": USER_AGENT})
    try:
        with opener(request, timeout=timeout) as response, target.open("wb") as output:
            shutil.copyfileobj(response, output)
    except (OSError, urllib.error.URLError) as error:
        raise UpdateError(str(error)) from error
    return target


def launch_installer(path: Path) -> bool:
    """Запускает скачанный установщик. На Windows — через оболочку
    (`os.startfile`), чтобы сработал запрос UAC из манифеста установщика.
    Возвращает False, если запустить не удалось."""
    try:
        if hasattr(os, "startfile"):
            os.startfile(str(path))
        else:
            subprocess.Popen([str(path)])
    except OSError:
        return False
    return True
