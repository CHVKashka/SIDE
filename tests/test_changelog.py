"""Тесты журнала изменений и диалога «Что нового»."""

from __future__ import annotations

import pytest

from src import changelog
from src.i18n import t
from src.ui.dialogs.changelog_dialog import ChangelogDialog

EXPECTED_VERSIONS = ["1.4.0", "1.3.0", "1.2.0", "1.1.1", "1.1.0", "1.0.0"]


def test_versions_newest_first():
    assert changelog.versions() == EXPECTED_VERSIONS
    assert list(changelog.CHANGELOG) == EXPECTED_VERSIONS


def test_every_version_has_ru_and_en_texts():
    for version in EXPECTED_VERSIONS:
        entry = changelog.CHANGELOG[version]
        assert set(entry) == {"ru", "en"}
        for language in ("ru", "en"):
            lines = entry[language]
            assert lines, f"пустой список изменений: {version}/{language}"
            assert all(isinstance(line, str) and line.strip() for line in lines)


def test_v130_describes_new_features_ru():
    text = " ".join(changelog.CHANGELOG["1.3.0"]["ru"]).lower()
    for needle in (
        "настройки",
        "файл",
        "vs code",
        "сочетания клавиш",
        "горячие клавиши",
        "что нового",
        "библиотек",
        "зелёной папкой",
        "перетаскивание",
        "проводнике",
        "копировать путь",
    ):
        assert needle in text, needle


def test_v130_describes_new_features_en():
    text = " ".join(changelog.CHANGELOG["1.3.0"]["en"]).lower()
    for needle in (
        "settings",
        "file tab",
        "vs code",
        "shortcuts",
        "what's new",
        "libraries",
        "green folder",
        "drag and drop",
        "explorer",
        "copy path",
    ):
        assert needle in text, needle


def test_older_versions_cover_their_features():
    assert "всплывающее меню" in " ".join(changelog.CHANGELOG["1.2.0"]["ru"]).lower()
    assert "pop-up menu" in " ".join(changelog.CHANGELOG["1.2.0"]["en"]).lower()
    assert "CHVKashka/SIDE" in " ".join(changelog.CHANGELOG["1.1.1"]["ru"])
    assert "1.1.1" in " ".join(changelog.CHANGELOG["1.1.1"]["ru"])
    monitor = " ".join(changelog.CHANGELOG["1.1.0"]["ru"]).lower()
    for needle in ("монитор", "ondraw", "тачскрин"):
        assert needle in monitor, needle
    initial = " ".join(changelog.CHANGELOG["1.0.0"]["ru"]).lower()
    for needle in ("первый выпуск", "updater", "бейдж версии", "консоли", "дерева проекта"):
        assert needle in initial, needle


def test_changes_for_ru_and_en():
    ru = changelog.changes_for("1.3.0", "ru")
    en = changelog.changes_for("1.3.0", "en")
    assert ru == changelog.CHANGELOG["1.3.0"]["ru"]
    assert en == changelog.CHANGELOG["1.3.0"]["en"]
    assert ru != en
    assert "VS Code" in " ".join(ru)
    assert "VS Code" in " ".join(en)


def test_changes_for_default_language_is_ru():
    assert changelog.changes_for("1.2.0") == changelog.changes_for("1.2.0", "ru")


@pytest.mark.parametrize("language", ["de", "fr", "", "xx_YY"])
def test_changes_for_falls_back_to_ru(language):
    assert changelog.changes_for("1.3.0", language) == changelog.changes_for("1.3.0", "ru")


def test_changes_for_normalizes_language_code():
    assert changelog.changes_for("1.3.0", "EN") == changelog.changes_for("1.3.0", "en")
    assert changelog.changes_for("1.3.0", "en_US") == changelog.changes_for("1.3.0", "en")


def test_changes_for_unknown_version_returns_empty():
    assert changelog.changes_for("9.9.9") == []
    assert changelog.changes_for("") == []
    assert changelog.changes_for("1.3") == []


def test_changes_for_returns_copy():
    lines = changelog.changes_for("1.0.0")
    original = list(lines)
    lines.append("лишняя строка")
    assert changelog.CHANGELOG["1.0.0"]["ru"] == original
    assert changelog.changes_for("1.0.0") == original


@pytest.mark.parametrize("old_version", [None, "", "   "])
def test_changes_between_without_previous_version_shows_current(old_version):
    result = changelog.changes_between(old_version, "1.3.0")
    assert result == [("1.3.0", changelog.changes_for("1.3.0"))]
    assert changelog.changes_between(old_version, "1.3.0", "en") == [
        ("1.3.0", changelog.changes_for("1.3.0", "en"))
    ]


def test_changes_between_1_2_0_and_1_3_0_includes_only_1_3_0():
    result = changelog.changes_between("1.2.0", "1.3.0")
    assert [version for version, _lines in result] == ["1.3.0"]
    assert result[0][1] == changelog.changes_for("1.3.0")


def test_changes_between_1_1_0_and_1_3_0_is_newest_first():
    result = changelog.changes_between("1.1.0", "1.3.0")
    assert [version for version, _lines in result] == ["1.3.0", "1.2.0", "1.1.1"]
    for version, lines in result:
        assert lines == changelog.changes_for(version)


def test_changes_between_1_0_0_and_1_3_0():
    result = changelog.changes_between("1.0.0", "1.3.0")
    assert [version for version, _lines in result] == ["1.3.0", "1.2.0", "1.1.1", "1.1.0"]


def test_changes_between_uses_requested_language():
    result = changelog.changes_between("1.1.0", "1.3.0", "en")
    assert [version for version, _lines in result] == ["1.3.0", "1.2.0", "1.1.1"]
    for version, lines in result:
        assert lines == changelog.changes_for(version, "en")


def test_changes_between_same_or_newer_old_version_is_empty():
    assert changelog.changes_between("1.3.0", "1.3.0") == []
    assert changelog.changes_between("1.3.0", "1.2.0") == []
    assert changelog.changes_between("1.2.0", "1.1.1") == []


def test_changes_between_unknown_versions_is_empty():
    assert changelog.changes_between(None, "9.9.9") == []
    assert changelog.changes_between("1.2.0", "9.9.9") == []
    assert changelog.changes_between("0.0.1", "1.3.0") == []
    assert changelog.changes_between("unknown", "1.3.0") == []
    assert changelog.changes_between("1.2.0", "") == []


def test_reflected_in_dialog_flat_list(qapp):
    lines = ["Настройки в отдельном окне", "Горячие клавиши VS Code"]
    dialog = ChangelogDialog("1.3.0", lines)
    try:
        assert dialog.windowTitle() == t("changelog.title")
        assert dialog.text_browser is not None
        assert dialog.close_button is not None
        assert dialog.close_button.text() == t("changelog.close")

        content = dialog.text_browser.toPlainText()
        assert "1.3.0" in content
        # Заголовок версии строится через t('changelog.version', ...); если
        # ключ локали уже добавлен, он обязан содержать номер версии.
        heading = t("changelog.version", version="1.3.0")
        if heading != "changelog.version":
            assert "1.3.0" in heading
        for line in lines:
            assert line in content
    finally:
        dialog.deleteLater()
        qapp.processEvents()


def test_dialog_shows_version_even_without_locale_key(monkeypatch, qapp):
    # Пока ключ changelog.version не переведён, t() возвращает сам ключ —
    # номер версии всё равно должен попасть в заголовок.
    real_t = t

    def fake_t(key, **kwargs):
        if key == "changelog.version":
            return "changelog.version"
        return real_t(key, **kwargs)

    monkeypatch.setattr("src.ui.dialogs.changelog_dialog.t", fake_t)
    dialog = ChangelogDialog("1.3.0", ["Новое в версии"])
    try:
        content = dialog.text_browser.toPlainText()
        assert "1.3.0" in content
        assert "Новое в версии" in content
    finally:
        dialog.deleteLater()
        qapp.processEvents()


def test_dialog_grouped_changes_show_each_version(qapp):
    changes = [
        ("1.3.0", ["Новое в 1.3.0"]),
        ("1.2.0", ["Новое в 1.2.0"]),
        ("1.1.1", ["Новое в 1.1.1"]),
    ]
    dialog = ChangelogDialog("1.3.0", changes)
    try:
        content = dialog.text_browser.toPlainText()
        for version, lines in changes:
            assert version in content
            for line in lines:
                assert line in content
        positions = [content.index(version) for version, _lines in changes]
        assert positions == sorted(positions), "версии должны идти от новой к старой"
        assert changes[0][1][0] in content
        assert changes[1][1][0] in content
        assert changes[2][1][0] in content
    finally:
        dialog.deleteLater()
        qapp.processEvents()


def test_dialog_with_changes_between_output(qapp):
    changes = changelog.changes_between("1.1.0", "1.3.0")
    dialog = ChangelogDialog("1.3.0", changes)
    try:
        content = dialog.text_browser.toPlainText()
        assert "1.3.0" in content and "1.2.0" in content and "1.1.1" in content
        assert "1.1.0" not in content
        assert changelog.changes_for("1.3.0")[0] in content
        assert changelog.changes_for("1.1.1")[0] in content
    finally:
        dialog.deleteLater()
        qapp.processEvents()


def test_dialog_escapes_html_and_close_button_closes(qapp):
    dialog = ChangelogDialog("1.3.0", ["<b>не тег</b>", "a & b"])
    try:
        dialog.show()
        qapp.processEvents()
        assert dialog.isVisible()
        content = dialog.text_browser.toPlainText()
        assert "<b>не тег</b>" in content
        assert "a & b" in content
        dialog.close_button.click()
        qapp.processEvents()
        assert not dialog.isVisible()
    finally:
        dialog.deleteLater()
        qapp.processEvents()


def test_dialog_empty_changes_shows_version_heading(qapp):
    dialog = ChangelogDialog("1.3.0", [])
    try:
        content = dialog.text_browser.toPlainText()
        assert "1.3.0" in content
    finally:
        dialog.deleteLater()
        qapp.processEvents()
