"""Дерево проекта: корень проекта, папки (вкл. пустые), иконки, бейджи
каналов, контекстное меню."""

import pytest

from src.modules.project_tree_dock import ProjectTreeDock
from src.project.project import BroadcastConfig, Project, ReceiveConfig

FOLDER_ROLE = 0x0100 + 1  # Qt.ItemDataRole.UserRole + 1 из project_tree_dock


@pytest.fixture
def dock():
    return ProjectTreeDock()


@pytest.fixture
def project():
    project = Project(name="Demo")
    project.save_file("main.lua", "-- main\n")
    project.save_file("sub/helper.lua", "-- helper\n")
    project.save_file("sub/deep/inner.lua", "-- inner\n")
    project.save_file("z_root.lua", "-- z\n")
    return project


def visible_rows(dock: ProjectTreeDock) -> list[str]:
    """Текст всех узлов дерева в порядке прямого обхода (preorder DFS)."""
    rows: list[str] = []

    def walk(item):
        rows.append(item.text(0))
        for index in range(item.childCount()):
            walk(item.child(index))

    for index in range(dock.tree.topLevelItemCount()):
        walk(dock.tree.topLevelItem(index))
    return rows


def is_folder(item) -> bool:
    return item.data(0, FOLDER_ROLE) is not None


class TestTreeStructure:
    def test_root_node_holds_the_project_name(self, dock, project):
        dock.show_project(project)
        assert dock.tree.topLevelItemCount() == 1
        assert dock.tree.topLevelItem(0).text(0) == "Demo"
        assert is_folder(dock.tree.topLevelItem(0))

    def test_files_folders_and_empty_folders(self, dock, project, tmp_path):
        # Пустая папка существует только на диске — проект ещё не сохранён,
        # поэтому сначала сохраняем проект в tmp_path, затем создаём папку.
        project.path = tmp_path / "proj"
        project.write_all_files()
        (project.path / "empty_dir").mkdir()
        dock.show_project(project)
        rows = visible_rows(dock)
        assert rows == [
            "Demo",             # корень
            "main.lua",         # файлы корня
            "z_root.lua",
            "empty_dir",        # папки корня (вкл. пустую)
            "sub",
            "helper.lua",       # внутри папки: сначала файлы, затем подпапки
            "deep",
            "inner.lua",
        ]
        # пустая папка отображается и отмечена как папка
        empty = next(item for item in _walk(dock.tree.invisibleRootItem()) if item.text(0) == "empty_dir")
        assert is_folder(empty)
        assert empty.childCount() == 0

    def test_icons_on_files_and_folders(self, dock, project):
        dock.show_project(project)
        main_item = _find(dock, "main.lua")
        sub = _find(dock, "sub")
        assert not main_item.icon(0).isNull()
        assert not sub.icon(0).isNull()
        # иконки файлов и папок разные (description vs folder)
        assert main_item.icon(0).pixmap(24, 24).toImage() != sub.icon(0).pixmap(24, 24).toImage()

    def test_dirty_files_are_marked(self, dock, project):
        # Индикатор несохранённости — точка ПЕРЕД иконкой, рисует делегат
        # колонки имени (флаг в _DIRTY_ROLE, текст остаётся чистым).
        project.dirty.add("sub/helper.lua")
        dock.show_project(project)
        helper = _find(dock, "sub/helper.lua")
        assert helper.text(0) == "helper.lua"
        assert helper.data(0, 0x0100 + 2) is True
        assert not helper.icon(0).isNull()
        clean = _find(dock, "main.lua")
        assert clean.data(0, 0x0100 + 2) is None


def _walk(item):
    yield item
    for index in range(item.childCount()):
        yield from _walk(item.child(index))


def _find(dock: ProjectTreeDock, path: str):
    """Узел по полному пути: файл (UserRole) или папка/корень (_FOLDER_ROLE)."""
    for item in _walk(dock.tree.invisibleRootItem()):
        if item.data(0, 0x0100) == path or item.data(0, FOLDER_ROLE) == path:
            return item
    raise AssertionError(f"узел «{path}» не найден")


class TestExpansion:
    def test_show_project_expands_everything(self, dock, project):
        dock.show_project(project)
        assert all(not item.isHidden() for item in _walk(dock.tree.invisibleRootItem()))
        root = dock.tree.topLevelItem(0)
        assert root.isExpanded()
        sub = _find(dock, "sub")
        assert sub.isExpanded()

    def test_expansion_survives_refresh(self, dock, project):
        dock.show_project(project)
        _find(dock, "sub").setExpanded(False)  # свернули «sub»
        dock.refresh(project)                  # дерево пересобрано
        assert not _find(dock, "sub").isExpanded()
        _find(dock, "sub").setExpanded(True)
        dock.refresh(project)
        assert _find(dock, "sub").isExpanded()

    def test_new_folder_from_new_file_expands_by_default(self, dock, project):
        dock.show_project(project)
        project.save_file("brand_new/x.lua", "1")
        dock.refresh(project)
        assert _find(dock, "brand_new").isExpanded()

    def test_root_expansion_survives_refresh(self, dock, project):
        # Регрессия: бейджи каналов обновляются через refresh, и каждый раз
        # дерево сворачивалось до корневой папки — раскрытость корня не
        # отслеживалась наравне с папками.
        dock.show_project(project)
        assert dock.tree.topLevelItem(0).isExpanded()
        dock.tree.topLevelItem(0).setExpanded(False)  # свернули корень
        dock.refresh(project)
        assert not dock.tree.topLevelItem(0).isExpanded()
        dock.tree.topLevelItem(0).setExpanded(True)
        dock.refresh(project)
        assert dock.tree.topLevelItem(0).isExpanded()

    def test_indentation_and_minimums(self, dock):
        from src.modules.project_tree_dock import BADGE_BACKGROUND, BADGE_ICON_GAP, BADGE_ICON_SIZE, BADGE_RADIUS, TREE_INDENT, TREE_MIN_WIDTH

        assert dock.tree.indentation() == TREE_INDENT == 20
        # минимальная ширина — примерно на имя файла (бейджи могут скрыться)
        assert dock.tree.minimumWidth() == TREE_MIN_WIDTH == 120
        # последняя секция не растягивается — бейджи упакованы у правого края
        assert dock.tree.header().stretchLastSection() is False
        # константы, заданные пользователем
        assert BADGE_ICON_GAP == 8 and BADGE_ICON_SIZE == 16
        assert BADGE_BACKGROUND == "#3a3d46" and BADGE_RADIUS == 7
        # делегат имени стоит на колонке 0
        assert dock.tree.itemDelegateForColumn(0) is not dock.tree.itemDelegate()


class TestChannelBadges:
    def test_send_and_receive_counts(self, dock, project):
        project.broadcast["main.lua"] = BroadcastConfig("all", numbers=[1, 2], bools=[3])
        project.receive["main.lua"] = ReceiveConfig(
            sources=["sub/helper.lua"],
            numbers={"sub/helper.lua": [4, 5]},
            bools={"sub/helper.lua": [6]},
        )
        dock.show_project(project)
        main_item = _find(dock, "main.lua")
        assert main_item.text(2) == "3"   # отправка: 2 числа + 1 bool
        assert main_item.text(1) == "3"   # приём: 2 числа + 1 bool
        # иконку рисует делегат (в элементе её нет), у колонок есть делегаты
        assert main_item.icon(2).isNull() and main_item.icon(1).isNull()
        delegate = dock.tree.itemDelegateForColumn(2)
        assert delegate is dock.tree.itemDelegateForColumn(1) or delegate is not None

    def test_files_without_config_have_empty_badges(self, dock, project):
        dock.show_project(project)
        rx = _find(dock, "z_root.lua")
        assert rx.text(1) == "" and rx.text(2) == ""

    def test_badge_delegate_gap_and_icons(self, dock, project):
        from src.modules.project_tree_dock import BADGE_ICON_GAP, BADGE_ICON_SIZE

        assert BADGE_ICON_GAP == 8
        assert BADGE_ICON_SIZE == 16
        # колонки бейджей используют делегат с иконкой стрелки
        from src.modules.project_tree_dock import RECEIVE_ICON, SEND_ICON

        assert not SEND_ICON().isNull() and not RECEIVE_ICON().isNull()


class TestSignals:
    def test_double_click_emits_only_for_files(self, dock, project):
        dock.show_project(project)
        opened = []
        dock.fileActivated.connect(opened.append)
        root = dock.tree.topLevelItem(0)
        dock._on_item_double_clicked(root, 0)                    # корень проекта
        dock._on_item_double_clicked(_find(dock, "main.lua"), 0)  # файл
        dock._on_item_double_clicked(_find(dock, "sub"), 0)       # папка
        assert opened == ["main.lua"]


class TestContextMenu:
    def test_add_menu_targets(self, dock, project):
        dock.show_project(project)
        assert dock._context_add_target(_find(dock, "sub")) == "sub"
        assert dock._context_add_target(_find(dock, "sub/deep")) == "sub/deep"
        assert dock._context_add_target(_find(dock, "sub/deep/inner.lua")) == "sub/deep"
        assert dock._context_add_target(_find(dock, "main.lua")) == ""
        assert dock._context_add_target(dock.tree.topLevelItem(0)) == ""  # корень проекта
        assert dock._context_add_target(None) == ""

    def test_signals_for_folders_and_files_exist(self):
        for signal_name in ("luaAddRequested", "folderAddRequested", "folderRenameRequested",
                            "folderRemoveRequested", "fileRenameRequested", "fileRemoveRequested",
                            "fileLibrarySettingsRequested", "fileActivated"):
            assert hasattr(ProjectTreeDock, signal_name), signal_name


class TestBadgeVisibility:
    """Бейдж каналов показывается только при наличии места; иначе его
    индикаторы уходят в подсказку на названии."""

    def _project_with_badges(self):
        project = Project(name="Demo")
        project.save_file("main.lua", "-- main\n")
        project.save_file("sub/helper.lua", "-- helper\n")
        project.broadcast["main.lua"] = BroadcastConfig("all", numbers=[1, 2], bools=[3])
        project.receive["main.lua"] = ReceiveConfig(
            sources=["sub/helper.lua"],
            numbers={"sub/helper.lua": [4, 5]},
            bools={"sub/helper.lua": [6]},
        )
        project.broadcast["sub/helper.lua"] = BroadcastConfig("all", numbers=[1], bools=[])
        project.receive["sub/helper.lua"] = ReceiveConfig(
            sources=["main.lua"],
            numbers={"main.lua": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]},
            bools={},
        )
        return project

    def test_badge_columns_hidden_and_roles_stored(self, dock):
        project = self._project_with_badges()
        dock.show_project(project)
        assert dock.tree.isColumnHidden(1)
        assert dock.tree.isColumnHidden(2)
        main_item = _find(dock, "main.lua")
        assert main_item.data(0, 0x0100 + 3) == 3  # приём
        assert main_item.data(0, 0x0100 + 4) == 3  # отправка
        # скрытые колонки данных остаются заполненными для совместимости
        assert main_item.text(1) == "3" and main_item.text(2) == "3"

    def test_badge_hidden_when_no_room_and_tooltip_on_name(self, dock, qapp):
        project = self._project_with_badges()
        dock.show_project(project)
        dock.resize(120, 300)
        dock.show()
        qapp.processEvents()
        main_item = _find(dock, "main.lua")
        tooltip = main_item.toolTip(0)
        assert "Каналов на приём: 3" in tooltip
        assert "Каналов на отправку: 3" in tooltip
        # при достаточной ширине бейдж помещается — подсказка снимается
        dock.resize(700, 300)
        qapp.processEvents()
        assert main_item.toolTip(0) == ""

    def test_badge_fit_is_per_row(self, dock, qapp):
        from PyQt6.QtGui import QFontMetrics
        from src.modules.project_tree_dock import (
            BADGE_NAME_GAP,
            BADGE_RIGHT_MARGIN,
            NAME_TEXT_OFFSET,
            TREE_INDENT,
            _badge_fits,
            _badge_width,
        )

        project = self._project_with_badges()
        dock.show_project(project)
        dock.resize(400, 300)
        dock.show()
        qapp.processEvents()
        metrics = QFontMetrics(dock.tree.font())
        main_text = metrics.horizontalAdvance("main.lua")
        helper_text = metrics.horizontalAdvance("helper.lua")
        main_badge = _badge_width(metrics, 3, 3)
        helper_badge = _badge_width(metrics, 10, 1)
        assert _badge_width(metrics, 0, 0) == 0
        assert main_badge > _badge_width(metrics, 3, 0)
        assert not _badge_fits(1000, 0, metrics, 0, 0)
        assert not _badge_fits(0, main_text, metrics, 3, 3)
        main_available = (
            NAME_TEXT_OFFSET + main_text + BADGE_NAME_GAP + BADGE_RIGHT_MARGIN + main_badge
        )
        helper_available = (
            NAME_TEXT_OFFSET + helper_text + BADGE_NAME_GAP + BADGE_RIGHT_MARGIN + helper_badge
        )
        assert _badge_fits(main_available, main_text, metrics, 3, 3)
        assert not _badge_fits(main_available, helper_text, metrics, 10, 1)
        assert _badge_fits(helper_available, helper_text, metrics, 10, 1)
        # ширина вьюпорта, при которой main.lua ещё помещается, а helper.lua — уже нет
        main_viewport = main_available + 2 * TREE_INDENT
        helper_viewport = helper_available + 3 * TREE_INDENT
        assert helper_viewport - main_viewport > 10
        dock.tree.setFixedWidth((main_viewport + helper_viewport) // 2 + 2)
        qapp.processEvents()
        assert _find(dock, "main.lua").toolTip(0) == ""
        helper_tooltip = _find(dock, "sub/helper.lua").toolTip(0)
        assert "Каналов на приём: 10" in helper_tooltip
        assert "Каналов на отправку: 1" in helper_tooltip

    def test_badge_tooltip_text(self):
        from src.modules.project_tree_dock import _badge_tooltip

        both = _badge_tooltip(3, 5)
        assert "Каналов на приём: 3" in both
        assert "Каналов на отправку: 5" in both
        assert both.count("\n") == 1
        assert "Каналов на отправку" not in _badge_tooltip(3, 0)
        assert "Каналов на приём" not in _badge_tooltip(0, 5)
        assert _badge_tooltip(0, 0) == ""

    def test_hidden_badge_arrow_icon(self):
        from src.modules.project_tree_dock import (
            HIDDEN_BADGE_ARROW_GAP,
            HIDDEN_BADGE_ARROW_ICON,
            HIDDEN_BADGE_ARROW_SIZE,
        )

        assert HIDDEN_BADGE_ARROW_SIZE <= 14
        assert HIDDEN_BADGE_ARROW_GAP > 0
        assert not HIDDEN_BADGE_ARROW_ICON().isNull()

    def test_badge_hover_colors_and_row_alignment(self, dock):
        from PyQt6.QtCore import QRect
        from src.modules.project_tree_dock import (
            BADGE_BACKGROUND,
            BADGE_BACKGROUND_HOVER,
            HIDDEN_BADGE_ARROW_ICON_HOVER,
            _badge_rect,
        )

        def brightness(hex_color: str) -> int:
            return sum(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))

        assert brightness(BADGE_BACKGROUND_HOVER) > brightness(BADGE_BACKGROUND)
        assert not HIDDEN_BADGE_ARROW_ICON_HOVER().isNull()
        row = QRect(0, 0, 200, 18)
        badge = _badge_rect(row, 80)
        assert badge.height() == 18
        assert badge.top() >= row.top() and badge.bottom() <= row.bottom()
        assert badge.right() <= row.right()
        assert dock.tree.hasMouseTracking()
        assert dock.tree.viewport().hasMouseTracking()


class TestFileStatus:
    ROLE = 0x0100 + 5

    def test_default_status_is_idle(self, dock, project):
        from src.modules.project_tree_dock import STATUS_IDLE

        dock.show_project(project)
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_IDLE

    def test_set_file_status_updates_role_and_survives_refresh(self, dock, project):
        from src.modules.project_tree_dock import STATUS_ERROR, STATUS_IDLE, STATUS_RUNNING

        dock.show_project(project)
        dock.set_file_status("main.lua", STATUS_RUNNING)
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_RUNNING
        dock.set_file_status("main.lua", STATUS_ERROR)
        dock.refresh(project)
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_ERROR
        dock.set_file_status("main.lua", "bogus")
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_IDLE

    def test_set_file_statuses_replaces_all(self, dock, project):
        from src.modules.project_tree_dock import STATUS_IDLE, STATUS_RUNNING

        dock.show_project(project)
        dock.set_file_statuses({"main.lua": STATUS_RUNNING, "z_root.lua": "bogus"})
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_RUNNING
        assert _find(dock, "z_root.lua").data(0, self.ROLE) == STATUS_IDLE
        dock.set_file_statuses({})
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_IDLE

    def test_show_project_clears_previous_statuses(self, dock, project):
        from src.modules.project_tree_dock import STATUS_IDLE, STATUS_RUNNING

        dock.show_project(project)
        dock.set_file_status("main.lua", STATUS_RUNNING)
        dock.show_project(project)
        assert _find(dock, "main.lua").data(0, self.ROLE) == STATUS_IDLE

    def test_dot_badge_only_when_file_has_channels_or_is_active(self, dock):
        from PyQt6.QtGui import QFontMetrics
        from src.modules.project_tree_dock import (
            STATUS_ERROR,
            STATUS_IDLE,
            STATUS_RUNNING,
            _badge_width,
        )

        project = Project(name="Demo")
        project.save_file("main.lua", "-- main\n")
        dock.show_project(project)
        metrics = QFontMetrics(dock.tree.font())
        assert _badge_width(metrics, 0, 0, STATUS_IDLE) == 0
        assert _badge_width(metrics, 0, 0, STATUS_RUNNING) > 0
        assert _badge_width(metrics, 0, 0, STATUS_ERROR) > 0

    def test_status_dot_colors(self):
        from src.modules.project_tree_dock import (
            STATUS_DOT_COLORS,
            STATUS_ERROR,
            STATUS_IDLE,
            STATUS_RUNNING,
        )

        assert STATUS_DOT_COLORS[STATUS_IDLE] == "#8a8f99"
        assert STATUS_DOT_COLORS[STATUS_RUNNING] == "#4caf50"
        assert STATUS_DOT_COLORS[STATUS_ERROR] == "#e05252"

    def test_hidden_badge_tooltip_mentions_status(self):
        from src.modules.project_tree_dock import (
            STATUS_ERROR,
            STATUS_RUNNING,
            _badge_tooltip,
        )

        assert "Файл запущен" in _badge_tooltip(0, 0, STATUS_RUNNING)
        assert "Файл выпал в ошибку" in _badge_tooltip(0, 0, STATUS_ERROR)
        assert _badge_tooltip(0, 0) == ""

    def test_selected_badge_color_is_lighter_than_selection(self):
        from PyQt6.QtGui import QColor
        from src.modules.project_tree_dock import _selected_badge_color

        selection = QColor("#3592c4")
        selected = _selected_badge_color(selection)
        assert selected.lightness() > selection.lightness()
        assert selected.name() == "#3da8e1"

    def test_paint_badge_uses_lighter_selection_color_when_selected(self, qapp):
        from PyQt6.QtCore import QRect
        from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
        from src.modules.project_tree_dock import _paint_badge, _selected_badge_color

        selection = QColor("#3592c4")
        selected = _selected_badge_color(selection)
        image = QImage(140, 30, QImage.Format.Format_ARGB32)
        image.fill(QColor("#000000"))
        painter = QPainter(image)
        _paint_badge(
            painter, QRect(0, 0, 120, 18), QFontMetrics(QFont()), 3, 2,
            QColor("#ffffff"), selected=True, selected_color=selected,
        )
        painter.end()
        pixel = image.pixelColor(4, 9)
        assert pixel.name() == selected.name()
        assert pixel.lightness() > selection.lightness()

    def test_status_dot_is_left_of_indicators(self, dock):
        from PyQt6.QtGui import QFontMetrics
        from src.modules.project_tree_dock import (
            STATUS_DOT_GAP,
            STATUS_DOT_SIZE,
            STATUS_IDLE,
            _badge_width,
        )

        metrics = QFontMetrics(dock.tree.font())
        badge = _badge_width(metrics, 3, 0, STATUS_IDLE)
        without_dot = 2 * 7 + 16 + 8 + metrics.horizontalAdvance("3")
        assert badge == without_dot + STATUS_DOT_SIZE + STATUS_DOT_GAP

    @pytest.mark.parametrize("status", ["idle", "running", "error"])
    def test_paint_badge_draws_status_dot_color(self, qapp, status):
        from PyQt6.QtCore import QRect
        from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter
        from src.modules.project_tree_dock import (
            BADGE_PADDING,
            STATUS_DOT_COLORS,
            STATUS_DOT_SIZE,
            _paint_badge,
        )

        image = QImage(140, 30, QImage.Format.Format_ARGB32)
        image.fill(QColor("#000000"))
        painter = QPainter(image)
        _paint_badge(
            painter, QRect(0, 0, 120, 18), QFontMetrics(QFont()), 3, 2,
            QColor("#ffffff"), status=status,
        )
        painter.end()
        dot_center = image.pixelColor(BADGE_PADDING + STATUS_DOT_SIZE // 2, 9)
        assert dot_center.name() == STATUS_DOT_COLORS[status]
