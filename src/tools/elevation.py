"""Запуск elevated-помощника записи файлов через UAC (Windows).

При `PermissionError` на записи файлов проекта MainWindow предлагает
пользователю запросить права администратора. Здесь — низкоуровневая часть:
создание временного манифеста, `ShellExecuteExW(runas)`, ожидание процесса и
разбор результата. Модуль не зависит от Qt, чтобы его можно было тестировать
отдельно.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import sys
import tempfile
from pathlib import Path

from src.tools.elevated_write import ELEVATED_ROOT_FLAG, ELEVATED_WRITE_FLAG

SEE_MASK_NOCLOSEPROCESS = 0x00000040
SW_HIDE = 0
INFINITE = 0xFFFFFFFF
ERROR_CANCELLED = 1223


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("fMask", wt.ULONG),
        ("hwnd", wt.HWND),
        ("lpVerb", wt.LPCWSTR),
        ("lpFile", wt.LPCWSTR),
        ("lpParameters", wt.LPCWSTR),
        ("lpDirectory", wt.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", ctypes.c_void_p),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wt.LPCWSTR),
        ("hkeyClass", ctypes.c_void_p),
        ("dwHotKey", wt.DWORD),
        ("hIcon", wt.HANDLE),
        ("hProcess", wt.HANDLE),
    ]


def _elevated_command(manifest_path: Path, root_path: Path) -> tuple[str, str]:
    """Команда запуска elevated-помощника для dev- и frozen-режима."""
    if getattr(sys, "frozen", False):
        return (
            sys.executable,
            f'{ELEVATED_WRITE_FLAG} "{manifest_path}" {ELEVATED_ROOT_FLAG} "{root_path}"',
        )
    main_script = Path(__file__).resolve().parents[2] / "main.py"
    return (
        sys.executable,
        f'"{main_script}" {ELEVATED_WRITE_FLAG} "{manifest_path}" {ELEVATED_ROOT_FLAG} "{root_path}"',
    )


def _run_shell_execute_ex(executable: str, params: str, directory: str) -> tuple[bool, int]:
    """Запускает процесс через `ShellExecuteExW(runas)` и ждёт завершения.

    Возвращает `(успех_запуска, код_выхода)`. При отмене UAC
    `успех_запуска=False`, `код_выхода=ERROR_CANCELLED`.
    """
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    info = _SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
    info.fMask = SEE_MASK_NOCLOSEPROCESS
    info.hwnd = None
    info.lpVerb = "runas"
    info.lpFile = executable
    info.lpParameters = params
    info.lpDirectory = directory
    info.nShow = SW_HIDE
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wt.BOOL
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return False, ctypes.get_last_error()
    if not info.hProcess:
        return False, 0
    try:
        kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
        kernel32.WaitForSingleObject.restype = wt.DWORD
        kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
        kernel32.GetExitCodeProcess.restype = wt.BOOL
        kernel32.CloseHandle.argtypes = [wt.HANDLE]
        kernel32.WaitForSingleObject(info.hProcess, INFINITE)
        code = wt.DWORD(0)
        kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        return True, code.value
    finally:
        kernel32.CloseHandle(info.hProcess)


def run_elevated_write(files: list[tuple[Path, str]], *, root: Path) -> tuple[bool, str]:
    """Пишет файлы через elevated-помощник. Возвращает `(успех, текст ошибки)`."""
    if sys.platform != "win32":
        return False, "Запрос прав администратора поддерживается только в Windows."
    manifest_path: Path | None = None
    error_path: Path | None = None
    try:
        fd, name = tempfile.mkstemp(prefix="swide-elevated-", suffix=".json")
        manifest_path = Path(name)
        with open(fd, "w", encoding="utf-8") as fh:
            json.dump(
                {"files": [{"path": str(path), "content": content} for path, content in files]},
                fh,
                ensure_ascii=False,
            )
        error_path = manifest_path.with_name(manifest_path.name + ".error.txt")
        executable, params = _elevated_command(manifest_path, root)
        started, code = _run_shell_execute_ex(executable, params, str(Path.cwd()))
        if not started:
            if code == ERROR_CANCELLED:
                return False, "Запрос прав администратора отменён."
            return False, f"Не удалось запустить запрос прав администратора (код {code})."
        if code == 0:
            return True, ""
        detail = ""
        if error_path.exists():
            try:
                detail = error_path.read_text(encoding="utf-8").strip()
            except OSError:
                detail = ""
        return False, detail or f"Помощник записи завершился с кодом {code}."
    except OSError as error:
        return False, str(error)
    finally:
        for path in (manifest_path, error_path):
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
