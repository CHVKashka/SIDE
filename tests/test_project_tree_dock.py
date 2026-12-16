"""Дерево проекта: корень проекта, папки (вкл. пустые), иконки, бейджи
каналов, контекстное меню."""

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt

from src.i18n import t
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


def _library_root(dock: ProjectTreeDock):
    """Верхнеуровневый узел «Библиотеки» (второй после корня проекта)."""
    assert dock.tree.topLevelItemCount() == 2
    return dock.tree.topLevelItem(1)


def _library_items(dock: ProjectTreeDock) -> dict[str, object]:
    root = _library_root(dock)
    return {root.child(i).text(0): root.child(i) for i in range(root.childCount())}


def _capture_signals(dock: ProjectTreeDock, *names: str) -> dict[str, list[tuple]]:
    """Подключает сборщики аргументов к сигналам дока."""
    captured: dict[str, list[tuple]] = {name: [] for name in names}
    for name in names:
        getattr(dock, name).connect(
            lambda *args, _name=name: captured[_name].append(args)
        )
    return captured


class TestLibrariesInTree:
    def test_no_libraries_root_without_libraries(self, dock, project):
        # Старые вызовы show_project(project) без библиотек не показывают
        # зелёную папку «Библиотеки».
        dock.show_project(project)
        assert dock.tree.topLevelItemCount() == 1
        assert dock._libraries is None
        assert dock._project is project

    def test_libraries_root_and_sorted_file_nodes(self, dock, project):
        from src.modules.project_tree_dock import (
            _FOLDER_ROLE,
            _LIBRARY_ROLE,
            _LIBRARY_ROOT_ROLE,
        )

        dock.show_project(project, ["zeta", "alpha.lua"])
        assert dock._libraries == ["zeta", "alpha.lua"]
        # корень проекта остаётся первым, папка библиотек — после него
        assert dock.tree.topLevelItem(0).text(0) == "Demo"
        root = _library_root(dock)
        assert root.text(0) == t("project_tree.libraries")
        assert root.data(0, _LIBRARY_ROOT_ROLE) is True
        assert root.data(0, _FOLDER_ROLE) is None
        assert root.data(0, Qt.ItemDataRole.UserRole) is None
        assert root.isExpanded()
        assert root.childCount() == 2
        first, second = root.child(0), root.child(1)
        # имена без .lua, отсортированные
        assert first.text(0) == "alpha" and second.text(0) == "zeta"
        for item, name in ((first, "alpha"), (second, "zeta")):
            assert item.data(0, Qt.ItemDataRole.UserRole) == name
            assert item.data(0, _LIBRARY_ROLE) is True
            assert item.data(0, _FOLDER_ROLE) is None
            assert item.toolTip(0) == name
        # _walk_items обходит и узлы библиотек
        assert [item.text(0) for item in dock._walk_items()] == [
            "Demo", "main.lua", "z_root.lua",
            "sub", "helper.lua", "deep", "inner.lua",
            t("project_tree.libraries"), "alpha", "zeta",
        ]

    def test_library_icons_are_green_and_distinct(self, dock, project):
        from src.modules.project_tree_dock import (
            FILE_ICON,
            FOLDER_ICON,
            LIBRARY_FILE_ICON,
            LIBRARY_FOLDER_ICON,
        )
        from src.ui.app_icons import tinted_icon

        def image(icon):
            return icon.pixmap(24, 24).toImage()

        assert image(LIBRARY_FOLDER_ICON()) == image(tinted_icon("folder", "#4caf50"))
        assert image(LIBRARY_FILE_ICON()) == image(tinted_icon("description", "#4caf50"))
        assert image(LIBRARY_FOLDER_ICON()) != image(FOLDER_ICON())
        assert image(LIBRARY_FILE_ICON()) != image(FILE_ICON())

        dock.show_project(project, ["lib"])
        root = _library_root(dock)
        assert image(root.icon(0)) == image(LIBRARY_FOLDER_ICON())
        assert image(root.child(0).icon(0)) == image(LIBRARY_FILE_ICON())

    def test_set_libraries_updates_existing_tree(self, dock, project):
        dock.show_project(project, [])
        assert dock.tree.topLevelItemCount() == 2
        dock.set_libraries(["b", "a"])
        root = _library_root(dock)
        assert [root.child(i).text(0) for i in range(root.childCount())] == ["a", "b"]
        # без проекта set_libraries только запоминает список
        dock.show_no_project()
        dock.set_libraries(["x"])
        assert dock._libraries == ["x"]
        assert dock.tree.topLevelItemCount() == 0

    def test_show_no_project_clears_libraries(self, dock, project):
        dock.show_project(project, ["alpha"])
        assert dock.tree.topLevelItemCount() == 2
        dock.show_no_project()
        assert dock.tree.topLevelItemCount() == 0
        assert dock._project is None
        assert dock._libraries is None
        assert dock._libraries_expanded is True

    def test_refresh_keeps_stored_libraries_and_accepts_new_list(self, dock, project):
        dock.show_project(project, ["b", "a"])
        dock.refresh(project)
        root = _library_root(dock)
        assert [root.child(i).text(0) for i in range(root.childCount())] == ["a", "b"]
        dock.refresh(project, ["c"])
        root = _library_root(dock)
        assert [root.child(i).text(0) for i in range(root.childCount())] == ["c"]

    def test_libraries_expansion_survives_refresh(self, dock, project):
        dock.show_project(project, ["a"])
        root = _library_root(dock)
        assert root.isExpanded()
        root.setExpanded(False)
        assert dock._libraries_expanded is False
        dock.refresh(project)
        assert not _library_root(dock).isExpanded()
        _library_root(dock).setExpanded(True)
        assert dock._libraries_expanded is True
        dock.refresh(project)
        assert _library_root(dock).isExpanded()

    def test_show_project_expands_libraries_by_default(self, dock, project):
        dock.show_project(project, ["a"])
        assert dock._libraries_expanded is True
        assert _library_root(dock).isExpanded()
        _library_root(dock).setExpanded(False)
        assert dock._libraries_expanded is False
        # новый проект/повторный show_project сбрасывает свёрнутость
        dock.show_project(project, ["a"])
        assert dock._libraries_expanded is True
        assert _library_root(dock).isExpanded()

    def test_badge_tooltips_skip_library_items(self, dock, project, qapp):
        project.broadcast["main.lua"] = BroadcastConfig("all", numbers=[1, 2], bools=[3])
        project.receive["main.lua"] = ReceiveConfig(
            sources=["sub/helper.lua"],
            numbers={"sub/helper.lua": [4, 5]},
            bools={"sub/helper.lua": [6]},
        )
        dock.show_project(project, ["lib"])
        dock.resize(120, 300)
        dock.show()
        qapp.processEvents()
        # подсказка библиотеки (имя) не затирается пустой строкой
        assert _library_root(dock).child(0).toolTip(0) == "lib"
        assert "Каналов на приём: 3" in _find(dock, "main.lua").toolTip(0)


class TestLibrarySignals:
    def test_double_click_library_file_emits_library_open(self, dock, project):
        dock.show_project(project, ["alpha"])
        opened: list[str] = []
        files: list[str] = []
        dock.libraryOpenRequested.connect(opened.append)
        dock.fileActivated.connect(files.append)
        project_root = dock.tree.topLevelItem(0)
        lib_root = _library_root(dock)
        dock._on_item_double_clicked(_find(dock, "main.lua"), 0)
        dock._on_item_double_clicked(project_root, 0)
        dock._on_item_double_clicked(_find(dock, "sub"), 0)
        dock._on_item_double_clicked(lib_root, 0)
        assert files == ["main.lua"]
        assert opened == []
        dock._on_item_double_clicked(lib_root.child(0), 0)
        assert opened == ["alpha"]
        assert files == ["main.lua"]

    def test_new_signals_exist(self):
        for signal_name in (
            "libraryOpenRequested",
            "libraryCreateRequested",
            "libraryApplyRequested",
            "libraryDisableRequested",
            "libraryRenameRequested",
            "libraryDeleteRequested",
            "fileMoveRequested",
            "fileToLibraryRequested",
            "libraryToProjectRequested",
            "openInExplorerRequested",
            "copyPathRequested",
        ):
            assert hasattr(ProjectTreeDock, signal_name), signal_name


class TestDragAndDrop:
    def test_drag_drop_flags_enabled(self, dock):
        from PyQt6.QtWidgets import QAbstractItemView

        tree = dock.tree
        assert tree.dragEnabled()
        assert tree.acceptDrops()
        assert tree.showDropIndicator()
        assert tree.dragDropMode() == QAbstractItemView.DragDropMode.DragDrop
        assert tree.defaultDropAction() == Qt.DropAction.MoveAction

    def test_project_file_drop_onto_project_folder_and_root(self, dock, project):
        dock.show_project(project)
        events = _capture_signals(dock, "fileMoveRequested")
        dock._on_drop_requested(_find(dock, "z_root.lua"), _find(dock, "sub"))
        assert events["fileMoveRequested"] == [("z_root.lua", "sub")]
        dock._on_drop_requested(_find(dock, "sub/helper.lua"), dock.tree.topLevelItem(0))
        assert events["fileMoveRequested"][-1] == ("sub/helper.lua", "")

    def test_project_file_drop_onto_project_file_targets_parent(self, dock, project):
        dock.show_project(project)
        events = _capture_signals(dock, "fileMoveRequested")
        # цель — файл: переносим в его папку
        dock._on_drop_requested(_find(dock, "z_root.lua"), _find(dock, "sub/helper.lua"))
        assert events["fileMoveRequested"] == [("z_root.lua", "sub")]
        # уже в целевой папке — no-op
        dock._on_drop_requested(_find(dock, "z_root.lua"), dock.tree.topLevelItem(0))
        dock._on_drop_requested(_find(dock, "sub/helper.lua"), _find(dock, "sub"))
        dock._on_drop_requested(_find(dock, "main.lua"), _find(dock, "z_root.lua"))
        assert events["fileMoveRequested"] == [("z_root.lua", "sub")]

    def test_project_file_drop_onto_libraries(self, dock, project):
        dock.show_project(project, ["alpha"])
        events = _capture_signals(dock, "fileMoveRequested", "fileToLibraryRequested")
        lib_root = _library_root(dock)
        dock._on_drop_requested(_find(dock, "sub/helper.lua"), lib_root)
        dock._on_drop_requested(_find(dock, "main.lua"), lib_root.child(0))
        assert events["fileToLibraryRequested"] == [("sub/helper.lua",), ("main.lua",)]
        assert events["fileMoveRequested"] == []

    def test_library_file_drop_onto_project(self, dock, project):
        dock.show_project(project, ["alpha", "beta"])
        events = _capture_signals(dock, "libraryToProjectRequested", "fileMoveRequested")
        lib_root = _library_root(dock)
        alpha = _library_items(dock)["alpha"]
        beta = _library_items(dock)["beta"]
        project_root = dock.tree.topLevelItem(0)
        dock._on_drop_requested(alpha, _find(dock, "sub"))
        dock._on_drop_requested(alpha, project_root)
        dock._on_drop_requested(alpha, _find(dock, "sub/deep/inner.lua"))
        dock._on_drop_requested(alpha, _find(dock, "main.lua"))
        assert events["libraryToProjectRequested"] == [
            ("alpha", "sub"),
            ("alpha", ""),
            ("alpha", "sub/deep"),
            ("alpha", ""),
        ]
        # библиотека -> библиотеки — no-op
        dock._on_drop_requested(alpha, lib_root)
        dock._on_drop_requested(alpha, beta)
        assert len(events["libraryToProjectRequested"]) == 4
        assert events["fileMoveRequested"] == []

    def test_folders_roots_and_missing_target_do_not_emit(self, dock, project):
        dock.show_project(project, ["alpha"])
        events = _capture_signals(
            dock,
            "fileMoveRequested",
            "fileToLibraryRequested",
            "libraryToProjectRequested",
        )
        lib_root = _library_root(dock)
        project_root = dock.tree.topLevelItem(0)
        dock._on_drop_requested(_find(dock, "sub"), _find(dock, "main.lua"))
        dock._on_drop_requested(project_root, _find(dock, "sub"))
        dock._on_drop_requested(lib_root, _find(dock, "sub"))
        dock._on_drop_requested(_find(dock, "main.lua"), None)
        dock._on_drop_requested(None, _find(dock, "sub"))
        assert all(not emitted for emitted in events.values())

    def test_tree_drop_event_emits_drop_requested_without_visual_move(
        self, dock, project, monkeypatch
    ):
        dock.show_project(project, ["alpha"])
        tree = dock.tree
        source = _find(dock, "main.lua")
        target = _find(dock, "sub")
        monkeypatch.setattr(tree, "itemAt", lambda _position: target)

        received = []
        tree.dropRequested.connect(lambda s, t_item: received.append((s, t_item)))
        events = _capture_signals(dock, "fileMoveRequested")

        class FakeEvent:
            def __init__(self, source_obj):
                self._source = source_obj
                self.accepted = False
                self.ignored = False
                self.drop_action = None

            def source(self):
                return self._source

            def acceptProposedAction(self):
                self.accepted = True

            def accept(self):
                self.accepted = True

            def ignore(self):
                self.ignored = True

            def setDropAction(self, action):
                self.drop_action = action

            def position(self):
                return QPointF(0, 0)

        # startDrag запоминает только файлы; папка не перетаскивается
        tree.setCurrentItem(_find(dock, "sub"))
        tree.startDrag(Qt.DropAction.MoveAction)
        assert tree._drag_source_item is _find(dock, "sub")
        assert not tree._is_file_item(tree._drag_source_item)
        assert tree._is_file_item(source)
        assert tree._is_file_item(_library_root(dock).child(0))
        assert not tree._is_file_item(tree.topLevelItem(0))
        assert not tree._is_file_item(_library_root(dock))

        tree._drag_source_item = source
        enter = FakeEvent(tree)
        tree.dragEnterEvent(enter)
        assert enter.accepted and not enter.ignored
        move = FakeEvent(tree)
        tree.dragMoveEvent(move)
        assert move.accepted and not move.ignored

        drop = FakeEvent(tree)
        tree.dropEvent(drop)
        assert drop.accepted and not drop.ignored
        # не MoveAction: Qt не должен визуально удалять источник
        assert drop.drop_action == Qt.DropAction.CopyAction
        assert received == [(source, target)]
        assert events["fileMoveRequested"] == [("main.lua", "sub")]
        # встроенного перемещения нет: узел остался файлом в корне
        assert _find(dock, "main.lua") is source

        # внешний источник (source is None) и папка не принимаются
        foreign = FakeEvent(None)
        tree.dragEnterEvent(foreign)
        assert foreign.ignored
        tree._drag_source_item = _find(dock, "sub")
        folder_enter = FakeEvent(tree)
        tree.dragEnterEvent(folder_enter)
        assert folder_enter.ignored
        folder_drop = FakeEvent(tree)
        tree.dropEvent(folder_drop)
        assert folder_drop.ignored
        assert events["fileMoveRequested"] == [("main.lua", "sub")]


class _FakeSignal:
    def __init__(self):
        self._slots = []

    def connect(self, slot):
        self._slots.append(slot)

    def emit(self, *args):
        for slot in list(self._slots):
            slot(*args)


class _FakeAction:
    def __init__(self, text: str, menu=None):
        self._text = text
        self.triggered = _FakeSignal()
        self._menu = menu

    def text(self) -> str:
        return self._text

    def menu(self):
        return self._menu

    def trigger(self) -> None:
        self.triggered.emit()


class _FakeMenu:
    """Заглушка QMenu: записывает действия, не открывая модальное меню."""

    def __init__(self, *args, **kwargs):
        self._actions: list[_FakeAction] = []
        self.exec_called = False

    def addAction(self, *args) -> _FakeAction:
        action = _FakeAction(args[-1] if args else "")
        self._actions.append(action)
        return action

    def addMenu(self, *args):
        submenu = _FakeMenu()
        self._actions.append(_FakeAction(args[-1] if args else "", menu=submenu))
        return submenu

    def addSeparator(self) -> None:
        pass

    def actions(self) -> list[_FakeAction]:
        return list(self._actions)

    def exec(self, *args, **kwargs) -> None:
        self.exec_called = True


@pytest.fixture
def fake_menus(monkeypatch):
    import src.modules.project_tree_dock as module

    created: list[_FakeMenu] = []

    class RecordingMenu(_FakeMenu):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(self)

    monkeypatch.setattr(module, "QMenu", RecordingMenu)
    return created


def _open_menu(dock: ProjectTreeDock, item, menus, monkeypatch) -> list[_FakeAction]:
    """Открывает контекстное меню для узла через заглушку QMenu."""
    menus.clear()
    monkeypatch.setattr(dock.tree, "itemAt", lambda _position: item)
    dock._on_context_menu(QPoint(0, 0))
    assert len(menus) == 1
    menu = menus[0]
    assert menu.exec_called
    return menu.actions()


def _top_level_actions(actions: list[_FakeAction]) -> list[_FakeAction]:
    """Действия верхнего уровня (без пункта-подменю «Добавить»)."""
    return [action for action in actions if action.menu() is None]


class TestContextMenuActions:
    def test_project_file_menu_keeps_actions_and_adds_explorer_and_copy(
        self, dock, project, fake_menus, monkeypatch
    ):
        dock.show_project(project)
        actions = _top_level_actions(
            _open_menu(dock, _find(dock, "main.lua"), fake_menus, monkeypatch)
        )
        assert [a.text() for a in actions] == [
            t("project_tree.library_settings"),
            t("project_tree.rename"),
            t("project_tree.delete"),
            t("project_tree.open_in_explorer"),
            t("project_tree.copy_path"),
        ]
        explorer = _capture_signals(dock, "openInExplorerRequested")
        copy = _capture_signals(dock, "copyPathRequested")
        actions[3].trigger()
        actions[4].trigger()
        assert explorer["openInExplorerRequested"] == [("project_file", "main.lua")]
        assert copy["copyPathRequested"] == [("project_file", "main.lua")]

    def test_project_folder_menu_emits_folder_kind(self, dock, project, fake_menus, monkeypatch):
        dock.show_project(project)
        actions = _top_level_actions(
            _open_menu(dock, _find(dock, "sub"), fake_menus, monkeypatch)
        )
        assert actions[-2].text() == t("project_tree.open_in_explorer")
        assert actions[-1].text() == t("project_tree.copy_path")
        explorer = _capture_signals(dock, "openInExplorerRequested")
        copy = _capture_signals(dock, "copyPathRequested")
        actions[-2].trigger()
        actions[-1].trigger()
        assert explorer["openInExplorerRequested"] == [("project_folder", "sub")]
        assert copy["copyPathRequested"] == [("project_folder", "sub")]

    def test_project_root_menu_emits_empty_folder_name(
        self, dock, project, fake_menus, monkeypatch
    ):
        dock.show_project(project)
        actions = _top_level_actions(
            _open_menu(dock, dock.tree.topLevelItem(0), fake_menus, monkeypatch)
        )
        explorer = _capture_signals(dock, "openInExplorerRequested")
        copy = _capture_signals(dock, "copyPathRequested")
        actions[-2].trigger()
        actions[-1].trigger()
        assert explorer["openInExplorerRequested"] == [("project_folder", "")]
        assert copy["copyPathRequested"] == [("project_folder", "")]

    def test_library_root_menu(self, dock, project, fake_menus, monkeypatch):
        dock.show_project(project, ["alpha"])
        lib_root = _library_root(dock)
        actions = _top_level_actions(
            _open_menu(dock, lib_root, fake_menus, monkeypatch)
        )
        assert [a.text() for a in actions] == [
            t("libraries.create"),
            t("project_tree.open_in_explorer"),
            t("project_tree.copy_path"),
        ]
        created = _capture_signals(dock, "libraryCreateRequested")
        explorer = _capture_signals(dock, "openInExplorerRequested")
        copy = _capture_signals(dock, "copyPathRequested")
        actions[0].trigger()
        actions[1].trigger()
        actions[2].trigger()
        assert created["libraryCreateRequested"] == [()]
        assert explorer["openInExplorerRequested"] == [("library_folder", "")]
        assert copy["copyPathRequested"] == [("library_folder", "")]
        assert dock._context_add_target(lib_root) == ""

    def test_library_file_menu(self, dock, project, fake_menus, monkeypatch):
        dock.show_project(project, ["alpha"])
        lib_root = _library_root(dock)
        lib_file = lib_root.child(0)
        actions = _top_level_actions(_open_menu(dock, lib_file, fake_menus, monkeypatch))
        assert [a.text() for a in actions] == [
            t("libraries.open"),
            t("libraries.apply"),
            t("libraries.disable"),
            t("libraries.rename"),
            t("libraries.delete"),
            t("project_tree.open_in_explorer"),
            t("project_tree.copy_path"),
        ]
        opened = _capture_signals(dock, "libraryOpenRequested")
        applied = _capture_signals(dock, "libraryApplyRequested")
        disabled = _capture_signals(dock, "libraryDisableRequested")
        renamed = _capture_signals(dock, "libraryRenameRequested")
        deleted = _capture_signals(dock, "libraryDeleteRequested")
        explorer = _capture_signals(dock, "openInExplorerRequested")
        copy = _capture_signals(dock, "copyPathRequested")
        for action in actions:
            action.trigger()
        assert opened["libraryOpenRequested"] == [("alpha",)]
        assert applied["libraryApplyRequested"] == [("alpha",)]
        assert disabled["libraryDisableRequested"] == [("alpha",)]
        assert renamed["libraryRenameRequested"] == [("alpha",)]
        assert deleted["libraryDeleteRequested"] == [("alpha",)]
        assert explorer["openInExplorerRequested"] == [("library_file", "alpha")]
        assert copy["copyPathRequested"] == [("library_file", "alpha")]
        assert dock._context_add_target(lib_file) == ""
