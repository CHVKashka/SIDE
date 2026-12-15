"""Помощник записи файлов проекта с правами администратора (UAC).

Запускается отдельным процессом из main.py с флагом `--elevated-write`:

    python main.py --elevated-write <manifest.json>
    StormworksIDE.exe --elevated-write <manifest.json>

Манифест — JSON `{"files": [{"path": "...", "content": "..."}]}`. Помощник
пишет файлы через `write_text_with_retry` и завершается с кодом 0 при успехе.
При ошибке рядом с манифестом создаётся `<manifest>.error.txt` с описанием.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from src.project.file_io import write_text_with_retry

ELEVATED_WRITE_FLAG = "--elevated-write"
ELEVATED_ROOT_FLAG = "--root"


def write_manifest(manifest_path: Path, root: Path) -> int:
    error_path = manifest_path.with_name(manifest_path.name + ".error.txt")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = data.get("files", [])
        if not isinstance(files, list):
            raise ValueError("manifest.files must be a list")
        root_resolved = root.resolve()
        for entry in files:
            if not isinstance(entry, dict) or "path" not in entry or "content" not in entry:
                raise ValueError("manifest entry must contain path and content")
            target = Path(str(entry["path"]))
            try:
                target.resolve().relative_to(root_resolved)
            except ValueError as error:
                raise ValueError(f"path outside project root: {target}") from error
            target.parent.mkdir(parents=True, exist_ok=True)
            write_text_with_retry(target, str(entry["content"]))
        return 0
    except Exception as error:
        try:
            error_path.write_text(f"{type(error).__name__}: {error}", encoding="utf-8")
        except OSError:
            pass
        return 1


def main(argv: list[str]) -> int:
    if ELEVATED_WRITE_FLAG not in argv or ELEVATED_ROOT_FLAG not in argv:
        return 2
    manifest_index = argv.index(ELEVATED_WRITE_FLAG)
    root_index = argv.index(ELEVATED_ROOT_FLAG)
    if manifest_index + 1 >= len(argv) or root_index + 1 >= len(argv):
        return 2
    return write_manifest(Path(argv[manifest_index + 1]), Path(argv[root_index + 1]))
