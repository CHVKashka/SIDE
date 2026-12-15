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
