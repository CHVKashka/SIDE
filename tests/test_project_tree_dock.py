"""Дерево проекта: папки, вложенные файлы, контекстное меню, развёрнутость."""

import pytest

from src.modules.project_tree_dock import ProjectTreeDock
from src.project.project import Project

FOLDER_ROLE = 0x0100 + 1  # Qt.ItemDataRole.UserRole + 1 из project_tree_dock


@pytest.fixture
def dock():
    return ProjectTreeDock()


@pytest.fixture
def project():
    project = Project.new_unsaved("Demo")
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


class TestTreeStructure:
    def test_flat_files_stay_on_top_level(self, dock):
        project = Project(name="Demo")
        project.save_file("a.lua", "1")
        project.save_file("b.lua", "2")
        dock.show_project(project)
        assert visible_rows(dock) == ["a.lua", "b.lua"]

    def test_folders_and_nested_files(self, dock, project):
        dock.show_project(project)
        assert visible_rows(dock) == [
            "main.lua",       # файлы и папки верхнего уровня — по алфавиту пути
            "sub",
            "deep",
            "inner.lua",     # sub/deep/inner.lua («deep» < «helper» по алфавиту)
            "helper.lua",    # sub/helper.lua
            "z_root.lua",
        ]
        assert dock.tree.topLevelItemCount() == 3

    def test_folder_nodes_carry_folder_path_and_files_carry_name(self, dock, project):
        dock.show_project(project)
        sub = dock.tree.topLevelItem(1)
        assert sub.text(0) == "sub"
        assert sub.data(0, FOLDER_ROLE) == "sub"
        assert sub.data(0, 0x0100) is None  # не файл
        deep = sub.child(0)
        assert deep.data(0, FOLDER_ROLE) == "sub/deep"
        inner = deep.child(0)
        assert inner.data(0, 0x0100) == "sub/deep/inner.lua"
        assert inner.data(0, FOLDER_ROLE) is None

    def test_dirty_files_are_marked(self, dock, project):
        project.dirty.add("sub/helper.lua")
        dock.show_project(project)
        helper = dock.tree.topLevelItem(1).child(1)
        assert helper.text(0) == "helper.lua •"

    def test_no_project(self, dock):
        dock.show_project(Project.new_unsaved("X"))
        dock.show_no_project()
        assert dock.tree.topLevelItemCount() == 0
        assert dock.project_label.text().strip()


class TestExpansion:
    def test_show_project_expands_everything(self, dock, project):
        dock.show_project(project)
        assert all(dock.tree.topLevelItem(i).isExpanded()
                   for i in range(dock.tree.topLevelItemCount()) if dock.tree.topLevelItem(i).childCount())

    def test_expansion_survives_refresh(self, dock, project):
        dock.show_project(project)
        dock.tree.topLevelItem(1).setExpanded(False)  # свернули «sub»
        dock.refresh(project)  # переименовали файл — дерево пересобрано
        assert not dock.tree.topLevelItem(1).isExpanded()
        dock.tree.topLevelItem(1).setExpanded(True)
        dock.refresh(project)
        assert dock.tree.topLevelItem(1).isExpanded()

    def test_new_folder_from_new_file_expands_by_default(self, dock, project):
        dock.show_project(project)
        project.save_file("brand_new/x.lua", "1")
        dock.refresh(project)
        folder = next(dock.tree.topLevelItem(i) for i in range(dock.tree.topLevelItemCount())
                     if dock.tree.topLevelItem(i).data(0, FOLDER_ROLE) == "brand_new")
        assert folder.isExpanded()


class TestSignals:
    def test_double_click_emits_only_for_files(self, dock, project, qapp):
        dock.show_project(project)
        opened = []
        dock.fileActivated.connect(opened.append)
        dock._on_item_double_clicked(dock.tree.topLevelItem(0), 0)          # main.lua
        dock._on_item_double_clicked(dock.tree.topLevelItem(1), 0)          # папка sub
        deep = dock.tree.topLevelItem(1).child(0).child(0)
        dock._on_item_double_clicked(deep, 0)                               # sub/deep/inner.lua
        assert opened == ["main.lua", "sub/deep/inner.lua"]


class TestContextMenu:
    def test_add_from_folder_item_targets_that_folder(self, dock, project):
        dock.show_project(project)
        item = dock.tree.topLevelItem(1)  # папка sub
        assert dock._context_add_target(item) == "sub"

    def test_add_from_file_targets_its_folder(self, dock, project):
        dock.show_project(project)
        inner = dock.tree.topLevelItem(1).child(0).child(0)  # sub/deep/inner.lua
        assert dock._context_add_target(inner) == "sub/deep"

    def test_add_from_root_file_targets_root(self, dock, project):
        dock.show_project(project)
        assert dock._context_add_target(dock.tree.topLevelItem(0)) == ""

    def test_add_with_no_item_targets_root(self, dock, project):
        dock.show_project(project)
        assert dock._context_add_target(None) == ""
