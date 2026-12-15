"""Elevated-помощник записи файлов (UAC): манифест, команда, запуск."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.tools import elevation
from src.tools.elevated_write import (
    ELEVATED_ROOT_FLAG,
    ELEVATED_WRITE_FLAG,
    main as elevated_main,
    write_manifest,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestElevatedWriteManifest:
    def test_writes_files_from_manifest(self, tmp_path):
        target = tmp_path / "sub" / "main.lua"
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps({"files": [{"path": str(target), "content": "x = 1\n"}]}),
            encoding="utf-8",
        )
        assert write_manifest(manifest, tmp_path) == 0
        assert target.read_text(encoding="utf-8") == "x = 1\n"

    def test_reports_error_and_writes_error_file(self, tmp_path):
        # Цель — существующая папка: запись в неё как в файл невозможна.
        target = tmp_path / "dir"
        target.mkdir()
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps({"files": [{"path": str(target), "content": "x"}]}),
            encoding="utf-8",
        )
        assert write_manifest(manifest, tmp_path) == 1
        error_file = manifest.with_name(manifest.name + ".error.txt")
        assert error_file.exists()
        assert "Error" in error_file.read_text(encoding="utf-8")

    def test_main_requires_flag_and_path(self, tmp_path):
        assert elevated_main([]) == 2
        assert elevated_main([ELEVATED_WRITE_FLAG]) == 2
        assert elevated_main([ELEVATED_WRITE_FLAG, "m.json"]) == 2
        target = tmp_path / "a.lua"
        manifest = tmp_path / "m.json"
        manifest.write_text(
            json.dumps({"files": [{"path": str(target), "content": "ok"}]}),
            encoding="utf-8",
        )
        assert elevated_main(
            [ELEVATED_WRITE_FLAG, str(manifest), ELEVATED_ROOT_FLAG, str(tmp_path)]
        ) == 0
        assert target.read_text(encoding="utf-8") == "ok"

    def test_rejects_path_outside_root(self, tmp_path):
        outside = tmp_path.parent / "outside.lua"
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps({"files": [{"path": str(outside), "content": "x"}]}),
            encoding="utf-8",
        )
        assert write_manifest(manifest, tmp_path) == 1
        assert not outside.exists()


class TestElevatedCommand:
    def test_dev_command_uses_main_script(self, monkeypatch):
        monkeypatch.delattr(sys, "frozen", raising=False)
        executable, params = elevation._elevated_command(Path("C:/tmp/m.json"), Path("C:/tmp/proj"))
        assert executable == sys.executable
        assert "main.py" in params
        assert ELEVATED_WRITE_FLAG in params
        assert ELEVATED_ROOT_FLAG in params

    def test_frozen_command_uses_exe(self, monkeypatch):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        executable, params = elevation._elevated_command(Path("C:/tmp/m.json"), Path("C:/tmp/proj"))
        assert executable == sys.executable
        assert params.startswith(ELEVATED_WRITE_FLAG)


class TestRunElevatedWrite:
    def test_success_cleans_manifest(self, tmp_path, monkeypatch):
        target = tmp_path / "a.lua"
        seen = {}

        def fake_run(executable, params, directory):
            seen["executable"] = executable
            seen["params"] = params
            seen["directory"] = directory
            return True, 0

        monkeypatch.setattr(elevation, "_run_shell_execute_ex", fake_run)
        ok, detail = elevation.run_elevated_write([(target, "new")], root=tmp_path)
        assert ok is True and detail == ""
        assert seen["executable"] == sys.executable
        assert ELEVATED_WRITE_FLAG in seen["params"]
        # Манифест удалён после завершения.
        manifest_path = Path(seen["params"].split('"')[3])
        assert not manifest_path.exists()

    def test_cancelled_uac_reports_message(self, monkeypatch):
        monkeypatch.setattr(elevation, "_run_shell_execute_ex", lambda *a: (False, elevation.ERROR_CANCELLED))
        ok, detail = elevation.run_elevated_write([(Path("C:/tmp/a.lua"), "new")], root=Path("C:/tmp"))
        assert ok is False
        assert "отменён" in detail

    def test_helper_failure_reports_error_file(self, tmp_path, monkeypatch):
        target = tmp_path / "a.lua"

        def fake_run(executable, params, directory):
            manifest_path = Path(params.split('"')[3])
            manifest_path.with_name(manifest_path.name + ".error.txt").write_text(
                "PermissionError: denied", encoding="utf-8"
            )
            return True, 1

        monkeypatch.setattr(elevation, "_run_shell_execute_ex", fake_run)
        ok, detail = elevation.run_elevated_write([(target, "new")], root=tmp_path)
        assert ok is False
        assert "PermissionError: denied" in detail


class TestMainFlagIntegration:
    def test_main_handles_elevated_write_flag(self, tmp_path):
        target = tmp_path / "main.lua"
        manifest = tmp_path / "manifest.json"
        manifest.write_text(
            json.dumps({"files": [{"path": str(target), "content": "x = 1\n"}]}),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "main.py"),
                ELEVATED_WRITE_FLAG,
                str(manifest),
                ELEVATED_ROOT_FLAG,
                str(tmp_path),
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert target.read_text(encoding="utf-8") == "x = 1\n"
