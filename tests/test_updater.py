"""Проверка обновлений на GitHub: версии, выбор ассета, загрузка."""

import io
import json
from pathlib import Path

import pytest

from src import updater
from src.updater import (
    INSTALLER_ASSET_NAME,
    UpdateError,
    UpdateInfo,
    _format_version,
    check_for_update,
    download_installer,
    is_newer_version,
    launch_installer,
    parse_version,
)
from src.version import APP_VERSION


class FakeResponse:
    def __init__(self, payload):
        self._data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
        self._position = 0

    def read(self, size=-1):
        if size is None or size < 0:
            chunk = self._data[self._position:]
            self._position = len(self._data)
            return chunk
        chunk = self._data[self._position:self._position + size]
        self._position += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def fake_opener(payload):
    calls = []

    def opener(request, timeout=0):
        calls.append((request, timeout))
        return FakeResponse(payload)

    return opener, calls


def release_payload(tag="v9.9.9", assets=None, body="notes"):
    if assets is None:
        assets = [{"name": INSTALLER_ASSET_NAME, "browser_download_url": "https://example.com/Setup.exe"}]
    return {
        "tag_name": tag,
        "html_url": "https://github.com/CHVKashka/StormworksIDE/releases/tag/" + tag,
        "body": body,
        "assets": assets,
    }


class TestVersionParsing:
    def test_parse_version(self):
        assert parse_version("v1.2.3") == (1, 2, 3)
        assert parse_version("1.10.0") == (1, 10, 0)
        assert parse_version(" release v2 ") == (2,)
        assert parse_version("no digits") is None
        assert parse_version("") is None

    def test_format_version_drops_prefix(self):
        assert _format_version("v1.2.0") == "1.2.0"
        assert _format_version("V2.0") == "2.0"

    @pytest.mark.parametrize("remote, current, expected", [
        ("v1.0.1", "1.0.0", True),
        ("v1.1.0", "1.0.9", True),
        ("v2.0.0", "1.99.99", True),
        ("v1.0.0", "1.0.0", False),
        ("v1.0.0", "1.0.1", False),
        ("v1.0", "1.0.0", False),
        ("v1.0.1", "1.0", True),
        ("garbage", "1.0.0", False),
        ("v1.0.0", "garbage", False),
    ])
    def test_is_newer_version(self, remote, current, expected):
        assert is_newer_version(remote, current) is expected


class TestCheckForUpdate:
    def test_returns_update_with_installer_asset(self):
        opener, calls = fake_opener(release_payload())
        info = check_for_update("1.0.0", opener=opener)
        assert isinstance(info, UpdateInfo)
        assert info.version == "9.9.9"
        assert info.tag_name == "v9.9.9"
        assert info.download_url == "https://example.com/Setup.exe"
        assert info.release_url.endswith("/v9.9.9")
        assert info.notes == "notes"
        request, timeout = calls[0]
        assert request.full_url == updater.RELEASE_API_URL
        assert "StormworksIDE/" in request.get_header("User-agent")
        assert timeout == updater.REQUEST_TIMEOUT_SECONDS

    def test_no_asset_still_reports_update_with_release_page(self):
        opener, _calls = fake_opener(release_payload(assets=[]))
        info = check_for_update("1.0.0", opener=opener)
        assert info is not None and info.download_url is None

    def test_same_or_older_version_returns_none(self):
        opener, _calls = fake_opener(release_payload(tag="v1.0.0"))
        assert check_for_update("1.0.0", opener=opener) is None
        opener, _calls = fake_opener(release_payload(tag="v0.9.0"))
        assert check_for_update("1.0.0", opener=opener) is None

    def test_network_error_becomes_update_error(self):
        def broken(request, timeout=0):
            raise OSError("no network")

        with pytest.raises(UpdateError):
            check_for_update("1.0.0", opener=broken)

    def test_bad_json_becomes_update_error(self):
        opener, _calls = fake_opener(b"{")
        with pytest.raises(UpdateError):
            check_for_update("1.0.0", opener=opener)

    def test_missing_tag_becomes_update_error(self):
        opener, _calls = fake_opener({"assets": []})
        with pytest.raises(UpdateError):
            check_for_update("1.0.0", opener=opener)


class TestDownloadInstaller:
    def test_downloads_into_destination(self, tmp_path):
        calls = []

        def opener(request, timeout=0):
            calls.append(request.full_url)
            return FakeResponse(b"installer-bytes")

        info = UpdateInfo("2.0.0", "v2.0.0", "https://example.com/Setup.exe", "https://example.com/rel")
        target = tmp_path / "setup.exe"
        result = download_installer(info, target, opener=opener)
        assert result == target
        assert target.read_bytes() == b"installer-bytes"
        assert calls == ["https://example.com/Setup.exe"]

    def test_without_download_url_raises(self, tmp_path):
        info = UpdateInfo("2.0.0", "v2.0.0", None, "https://example.com/rel")
        with pytest.raises(UpdateError):
            download_installer(info, tmp_path / "setup.exe")


class TestLaunchInstaller:
    def test_uses_startfile_on_windows_like_platforms(self, monkeypatch):
        started = []
        monkeypatch.setattr(updater.os, "startfile", lambda path: started.append(path), raising=False)
        assert launch_installer(Path("C:/Temp/setup.exe")) is True
        assert started == [str(Path("C:/Temp/setup.exe"))]

    def test_startfile_failure_returns_false(self, monkeypatch):
        def broken(path):
            raise OSError("nope")

        monkeypatch.setattr(updater.os, "startfile", broken, raising=False)
        assert launch_installer(Path("C:/Temp/setup.exe")) is False


class TestAppVersion:
    def test_version_matches_installer(self):
        repo_root = Path(__file__).resolve().parent.parent
        installer = (repo_root / "installer" / "StormworksIDE.iss").read_text(encoding="utf-8")
        assert f'#define public AppVersion "{APP_VERSION}"' in installer

    def test_default_current_version_is_used(self):
        assert check_for_update.__defaults__[0] == APP_VERSION

    def test_update_repository_points_to_public_release_repo(self):
        from src.version import GITHUB_REPOSITORY, GITHUB_URL

        assert GITHUB_REPOSITORY == "CHVKashka/SIDE"
        assert GITHUB_URL == "https://github.com/CHVKashka/SIDE"
        assert updater.RELEASE_API_URL == "https://api.github.com/repos/CHVKashka/SIDE/releases/latest"
        assert updater.RELEASES_PAGE_URL == "https://github.com/CHVKashka/SIDE/releases/latest"

    def test_main_starts_update_check_after_showing_window(self):
        repo_root = Path(__file__).resolve().parent.parent
        source = (repo_root / "main.py").read_text(encoding="utf-8")
        assert "window.start_update_check()" in source
        assert source.index("window.show()") < source.index("window.start_update_check()")
