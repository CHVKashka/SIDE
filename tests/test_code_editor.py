"""Редактор кода: комментирование, отступы, автозакрытие, поиск, зум, автодополнение."""

import pytest
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtGui import QKeyEvent, QTextCursor

from src.ui.code_editor import CodeEditor
from src.ui.lua import completion_stats
from src.ui.lua.lua_completion import KIND_CLASS, KIND_FUNCTION, KIND_VARIABLE, MEMBER_COMPLETIONS


@pytest.fixture
def editor() -> CodeEditor:
    editor = CodeEditor()
    editor.setPlainText("")
    return editor


def press(editor: CodeEditor, key: Qt.Key, text: str = "",
          modifiers=Qt.KeyboardModifier.NoModifier) -> None:
    editor.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, modifiers, text))


def cursor_in(editor: CodeEditor, position: int, anchor: int | None = None) -> None:
    cursor = QTextCursor(editor.document())
    cursor.setPosition(position)
    if anchor is not None:
        cursor.setPosition(anchor, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def block_position(editor: CodeEditor, line: int, column: int = 0) -> int:
    block = editor.document().findBlockByNumber(line)
    assert block.isValid(), f"нет строки {line}"
    return block.position() + column


def lines(editor: CodeEditor) -> list[str]:
    return editor.toPlainText().split("\n")


class TestLineComment:
    def test_comment_and_uncomment_single_line(self, editor):
        editor.setPlainText("local x = 1")
        cursor_in(editor, block_position(editor, 0, 5))
        editor.toggle_line_comment()
        assert lines(editor) == ["-- local x = 1"]
        editor.toggle_line_comment()
        assert lines(editor) == ["local x = 1"]

    def test_uncomment_without_space(self, editor):
        editor.setPlainText("--comment")
        cursor_in(editor, 2)
        editor.toggle_line_comment()
        assert lines(editor) == ["comment"]

    def test_indent_is_preserved(self, editor):
        editor.setPlainText("    local x = 1")
        cursor_in(editor, 5)
        editor.toggle_line_comment()
        assert lines(editor) == ["    -- local x = 1"]

    def test_tab_indent_is_preserved(self, editor):
        editor.setPlainText("\tlocal x = 1")
        cursor_in(editor, 1)
        editor.toggle_line_comment()
        assert lines(editor) == ["\t-- local x = 1"]

    def test_selection_comments_whole_lines_and_skips_empty(self, editor):
        editor.setPlainText("a\n\nb")
        cursor_in(editor, block_position(editor, 0, 1), block_position(editor, 2, 1))
        editor.toggle_line_comment()
        assert lines(editor) == ["-- a", "", "-- b"]

    def test_mixed_selection_comments_only_rest(self, editor):
        editor.setPlainText("-- a\nb")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        editor.toggle_line_comment()
        assert lines(editor) == ["-- a", "-- b"]

    def test_fully_commented_selection_uncomments(self, editor):
        editor.setPlainText("-- a\n-- b")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        editor.toggle_line_comment()
        assert lines(editor) == ["a", "b"]


class TestIndent:
    def test_tab_without_selection_inserts_tab(self, editor):
        editor.setPlainText("x")
        cursor_in(editor, 0)
        press(editor, Qt.Key.Key_Tab, "\t")
        assert editor.toPlainText() == "\tx"

    def test_tab_indents_every_selected_line(self, editor):
        editor.setPlainText("a\nb")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        press(editor, Qt.Key.Key_Tab, "\t")
        assert lines(editor) == ["\ta", "\tb"]

    def test_backtab_removes_up_to_four_spaces(self, editor):
        editor.setPlainText("  a\nb")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        press(editor, Qt.Key.Key_Backtab)
        assert lines(editor) == ["a", "b"]

    def test_backtab_removes_tab(self, editor):
        editor.setPlainText("\ta")
        cursor_in(editor, 0, 2)
        press(editor, Qt.Key.Key_Backtab)
        assert lines(editor) == ["a"]


class TestMoveLine:
    def test_move_down_keeps_offset(self, editor):
        editor.setPlainText("one\ntwo")
        cursor_in(editor, 1)  # внутри "one"
        editor.move_line_down()
        assert lines(editor) == ["two", "one"]
        assert editor.textCursor().positionInBlock() == 1

    def test_move_up(self, editor):
        editor.setPlainText("one\ntwo")
        cursor_in(editor, block_position(editor, 1, 1))
        editor.move_line_up()
        assert lines(editor) == ["two", "one"]
        assert editor.textCursor().positionInBlock() == 1

    def test_edges_are_noops(self, editor):
        editor.setPlainText("one\ntwo")
        cursor_in(editor, 0)
        editor.move_line_up()
        cursor_in(editor, block_position(editor, 1, 3))
        editor.move_line_down()
        assert lines(editor) == ["one", "two"]

    def test_moves_the_whole_selection(self, editor):
        editor.setPlainText("a\nb\nc")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        editor.move_line_down()
        assert lines(editor) == ["c", "a", "b"]


class TestAutoClose:
    def test_brackets(self, editor):
        editor.setPlainText("")
        press(editor, Qt.Key.Key_ParenLeft, "(")
        assert editor.toPlainText() == "()"
        assert editor.textCursor().position() == 1
        press(editor, Qt.Key.Key_ParenRight, ")")
        assert editor.toPlainText() == "()"  # перешагнули, не продублировали
        assert editor.textCursor().position() == 2

    def test_wraps_selection(self, editor):
        editor.setPlainText("abc")
        cursor_in(editor, 1, 3)
        press(editor, Qt.Key.Key_BracketLeft, "[")
        assert editor.toPlainText() == "a[bc]"
        assert editor.textCursor().selectedText() == "bc"

    def test_quote_pairs_and_skip(self, editor):
        editor.setPlainText("")
        press(editor, Qt.Key.Key_QuoteDbl, '"')
        assert editor.toPlainText() == '""'
        press(editor, Qt.Key.Key_QuoteDbl, '"')
        assert editor.toPlainText() == '""'
        assert editor.textCursor().position() == 2

    def test_quote_after_identifier_is_closing(self, editor):
        editor.setPlainText("s")
        cursor_in(editor, 1)
        press(editor, Qt.Key.Key_QuoteDbl, '"')
        assert editor.toPlainText() == 's"'


class TestEnter:
    def test_auto_end_after_function_line(self, editor):
        editor.setPlainText("function foo()")
        cursor_in(editor, len("function foo()"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["function foo()", "\t", "end"]
        assert editor.textCursor().position() == block_position(editor, 1, 1)

    def test_indented_function_gets_extra_indent(self, editor):
        editor.setPlainText("  function foo()")
        cursor_in(editor, len("  function foo()"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["  function foo()", "  \t", "  end"]

    def test_no_auto_end_when_already_closed(self, editor):
        editor.setPlainText("function foo()\nend")
        cursor_in(editor, len("function foo()"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["function foo()", "", "end"]  # свой `end` уже есть

    def test_no_auto_end_when_already_closed_with_tabs(self, editor):
        editor.setPlainText("\tfunction foo()\n\tend")
        cursor_in(editor, len("\tfunction foo()"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["\tfunction foo()", "\t", "\tend"]

    def test_new_line_keeps_indent(self, editor):
        editor.setPlainText("    local x")
        cursor_in(editor, len("    local x"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["    local x", "    "]

    def test_new_line_keeps_tab_indent(self, editor):
        editor.setPlainText("\tlocal x")
        cursor_in(editor, len("\tlocal x"))
        press(editor, Qt.Key.Key_Return, "\n")
        assert lines(editor) == ["\tlocal x", "\t"]

    def test_shift_enter_inserts_newline_without_completion(self, editor):
        editor.setPlainText("math.f")
        cursor_in(editor, len("math.f"))
        editor.show()
        editor._update_completer(force=True)
        assert editor._completer.popup().isVisible()
        press(editor, Qt.Key.Key_Return, "\n", Qt.KeyboardModifier.ShiftModifier)
        assert editor.toPlainText() == "math.f\n"
        assert not editor._completer.popup().isVisible()

    def test_enter_still_accepts_completion_when_popup_visible(self, editor):
        editor.setPlainText("math.f")
        cursor_in(editor, len("math.f"))
        editor.show()
        editor._update_completer(force=True)
        assert editor._completer.popup().isVisible()
        press(editor, Qt.Key.Key_Return, "\n")
        assert editor.toPlainText() == "math.floor"


class TestSearch:
    def test_bar_is_hidden_until_shown(self, editor):
        editor.show()  # isVisible() зависит от видимости родителей
        assert editor.search_bar_is_visible() is False
        shown = []
        editor.searchVisibilityChanged.connect(shown.append)
        editor.show_search()
        assert editor.search_bar_is_visible() is True
        assert shown == [True]
        editor.close_search()
        assert shown == [True, False]

    def test_find_count_and_navigation(self, editor):
        editor.setPlainText("one two one")
        editor.show_search()
        editor.search_edit.setText("one")
        assert editor._matches == [(0, 3), (8, 11)]
        assert editor.search_count.text() == "1/2"
        editor._go_next()
        assert editor.search_count.text() == "2/2"
        editor._go_next()  # по кругу
        assert editor.search_count.text() == "1/2"
        editor._go_prev()
        assert editor.search_count.text() == "2/2"

    def test_no_matches(self, editor):
        editor.setPlainText("abc")
        editor.show_search()
        editor.search_edit.setText("zz")
        assert editor.search_count.text() == "0/0"
        assert editor._matches == []

    def test_close_clears_highlights(self, editor):
        editor.setPlainText("one one")
        editor.show_search()
        editor.search_edit.setText("one")
        editor.close_search()
        assert editor._matches == []
        assert editor.search_count.text() == "0/0"


class TestZoom:
    def test_zoom_in_out_and_reset(self, editor):
        assert editor.font().pointSize() == CodeEditor.DEFAULT_FONT_SIZE
        editor.zoom_in()
        assert editor.font().pointSize() == CodeEditor.DEFAULT_FONT_SIZE + 1
        editor.zoom_out()
        assert editor.font().pointSize() == CodeEditor.DEFAULT_FONT_SIZE
        editor.reset_zoom()
        assert editor.font().pointSize() == CodeEditor.DEFAULT_FONT_SIZE

    def test_font_size_is_clamped(self, editor):
        for _ in range(100):
            editor.zoom_in()
        assert editor.font().pointSize() == CodeEditor.MAX_FONT_SIZE
        for _ in range(100):
            editor.zoom_out()
        assert editor.font().pointSize() == CodeEditor.MIN_FONT_SIZE

    def test_step_zoom_percent_does_not_drift(self, editor):
        percents = []
        for _ in range(4):
            editor.step_zoom_percent(25)
            percents.append(editor.zoom_percent())
        editor.step_zoom_percent(-25)
        percents.append(editor.zoom_percent())
        assert percents == [125, 150, 175, 200, 175]
        assert percents[3] - percents[0] == 3 * 25  # ровно 25 за клик, без накопления ошибки

    def test_zoom_percent_reflects_clamp(self, editor):
        editor.step_zoom_percent(1000)
        assert editor.font().pointSize() == CodeEditor.MAX_FONT_SIZE
        editor.step_zoom_percent(25)  # за границей — проценты не «копятся»
        assert editor.font().pointSize() == CodeEditor.MAX_FONT_SIZE

    def test_zoom_changed_signal(self, editor):
        emitted = []
        editor.zoomChanged.connect(emitted.append)
        editor.zoom_in()
        assert emitted == [round((CodeEditor.DEFAULT_FONT_SIZE + 1) / CodeEditor.DEFAULT_FONT_SIZE * 100)]


class TestMultiCursor:
    def test_typed_chars_go_to_all_cursors(self, editor):
        editor.setPlainText("ab\ncd")
        editor._extra_cursors = [QTextCursor(editor.document())]
        editor._extra_cursors[0].setPosition(1)
        cursor_in(editor, block_position(editor, 1, 1))
        press(editor, Qt.Key.Key_X, "x")
        assert lines(editor) == ["axb", "cxd"]
        assert editor._extra_cursors  # режим живёт

    def test_tab_goes_to_all_cursors_as_tab_char(self, editor):
        editor.setPlainText("ab\ncd")
        editor._extra_cursors = [QTextCursor(editor.document())]
        editor._extra_cursors[0].setPosition(1)
        cursor_in(editor, block_position(editor, 1, 1))
        press(editor, Qt.Key.Key_Tab, "\t")
        assert lines(editor) == ["a\tb", "c\td"]

    def test_escape_leaves_multi_cursor_mode(self, editor):
        editor.setPlainText("ab")
        editor._extra_cursors = [QTextCursor(editor.document())]
        press(editor, Qt.Key.Key_Escape)
        assert editor._extra_cursors == []

    def test_unsupported_key_exits_the_mode(self, editor):
        editor.setPlainText("ab")
        editor._extra_cursors = [QTextCursor(editor.document())]
        press(editor, Qt.Key.Key_Left, "", Qt.KeyboardModifier.NoModifier)  # стрелка вне набора
        assert editor._extra_cursors == []

    def test_column_cursors(self, editor):
        editor.setPlainText("abc\nlonger\nx")
        doc = editor.document()
        anchor = QTextCursor(doc)
        anchor.setPosition(2)  # строка 0, столбец 2
        current = QTextCursor(doc)
        current.setPosition(block_position(editor, 2, 1))  # строка 2, столбец 1
        cursors = editor._column_cursors(anchor, current)
        assert [c.selectedText() for c in cursors] == ["b", "o", ""]  # по столбцам 1..2
        assert cursors[2].positionInBlock() == 1  # короткая строка — курсор в конце


class TestIdentifierClassification:
    def test_local_variables_and_parameters(self):
        kinds = CodeEditor._classify_document_identifiers("local x = 1\nfunction f(a, b)")
        assert kinds["x"] == KIND_VARIABLE
        assert kinds["a"] == KIND_VARIABLE and kinds["b"] == KIND_VARIABLE
        assert kinds["f"] == KIND_FUNCTION

    def test_method_declaration_gives_class_and_function(self):
        kinds = CodeEditor._classify_document_identifiers("function T:m() end")
        assert kinds["T"] == KIND_CLASS
        assert kinds["m"] == KIND_FUNCTION

    def test_table_literal_is_class(self):
        kinds = CodeEditor._classify_document_identifiers("T = {}")
        assert kinds["T"] == KIND_CLASS

    def test_function_kind_is_not_downgraded(self):
        kinds = CodeEditor._classify_document_identifiers("function f() end\nf = 1")
        assert kinds["f"] == KIND_FUNCTION

    def test_unknown_identifiers_default_to_variable(self):
        kinds = CodeEditor._classify_document_identifiers("y + 1")
        assert kinds["y"] == KIND_VARIABLE


class TestCompletionItems:
    def test_static_and_document_items(self, editor):
        editor.setPlainText("local myVar = 1\n")
        items = {item.name: item.kind for item in editor._completion_items(None)}
        assert "myVar" in items and items["myVar"] == KIND_VARIABLE
        assert "onTick" in items
        assert "print" in items

    def test_include_only_in_library_files(self, editor):
        assert "include" not in {item.name for item in editor._completion_items(None)}
        editor.set_library_file_context(True)
        assert "include" in {item.name for item in editor._completion_items(None)}
        editor.set_library_file_context(False)
        assert "include" not in {item.name for item in editor._completion_items(None)}

    def test_library_functions_are_offered(self, editor):
        editor.set_library_functions(["myFunc"])
        items = {item.name: item.kind for item in editor._completion_items(None)}
        assert items["myFunc"] == KIND_FUNCTION

    def test_builtins_for_member_context(self, editor):
        editor.setPlainText("")
        names = {item.name for item in editor._member_completions_for("math")}
        assert "floor" in names and "sqrt" in names

    def test_document_table_members(self, editor):
        editor.setPlainText("T = {a = 1, b = function() end, sub = {c = 2}}\n")
        items = {item.name: item.kind for item in editor._member_completions_for("T")}
        assert items == {"a": KIND_VARIABLE, "b": KIND_FUNCTION, "sub": KIND_CLASS}
        assert {i.name for i in editor._member_completions_for("T.sub")} == {"c"}

    def test_methods_and_fields_declared_outside_literal(self, editor):
        editor.setPlainText("function T:meth() end\nT.field = 5\nT.fn = function() end\n")
        items = {item.name: item.kind for item in editor._member_completions_for("T")}
        assert items["meth"] == KIND_FUNCTION
        assert items["field"] == KIND_VARIABLE
        assert items["fn"] == KIND_FUNCTION

    def test_aliases_resolve_to_members(self, editor):
        editor.setPlainText("local m = math\n")
        assert {i.name for i in editor._member_completions_for("m")} == \
            {i.name for i in editor._member_completions_for("math")}

    @pytest.mark.xfail(
        strict=True,
        reason="строковые ключи таблиц уничтожаются _strip_comments_and_strings до сканирования: "
               "_scan_table_literal видит только пробелы вместо содержимого кавычек "
               "(заявлено в докстринге, но в этом конвейере не работает)",
    )
    def test_string_keys_in_table_literal(self, editor):
        editor.setPlainText('T = {["key with spaces"] = 1}\n')
        assert {i.name for i in editor._member_completions_for("T")} == {"key with spaces"}

    def test_declarations_inside_comments_and_strings_are_ignored(self, editor):
        editor.setPlainText('--[[ T = {fake = 1} ]]\ns = "U = {also_fake = 1}"\n--[note]\nT = {real = 1}\n')
        assert {i.name for i in editor._member_completions_for("T")} == {"real"}

    def test_usage_statistics_promote_frequent_members(self, editor):
        editor.setPlainText("math.")
        cursor_in(editor, 5)
        for _ in range(3):
            completion_stats.record_usage("math", "floor")
        completion_stats.record_usage("math", "sqrt")
        editor._update_completer(force=True)
        row_names = [editor._completer_model.item(i).text()
                     for i in range(editor._completer_model.rowCount())]
        assert row_names[0] == "floor"
        assert "sqrt" in row_names

    def test_insert_completion_replaces_prefix_and_records_usage(self, editor):
        editor.setPlainText("math.f")
        cursor_in(editor, len("math.f"))
        editor._update_completer(force=True)
        editor._insert_completion("floor")
        assert editor.toPlainText() == "math.floor"
        assert completion_stats.usage_counts("math").get("floor") == 1


class TestHelpers:
    def test_strip_comments_and_strings(self):
        strip = CodeEditor._strip_comments_and_strings
        assert strip("x = 1 -- comment\ny = 2") == "x = 1 y = 2"  # \n съедается комментарием
        assert strip("x = 1 --[[ long\ncomment ]] y = 2") == "x = 1  y = 2"
        assert strip('a = "x, y"') == 'a = "    "'
        assert strip("s = [[text]]") == "s =  "
        assert strip("--[note]\nT = {}") == "T = {}"  # регрессия: не длинный комментарий

    def test_table_literal_end(self):
        text = '{a = {b = 1}, c = "}"}'
        assert CodeEditor._table_literal_end(text, 0) == len(text) - 1  # `}` внутри строки не считается

    def test_skip_expr(self):
        text = "f(x, y), b = 2"
        assert CodeEditor._skip_expr(text, 0) == text.index(", b") + 1

    def test_find_function_end(self):
        assert CodeEditor._find_function_end("function() end", 0) == len("function() end")
        assert CodeEditor._find_function_end("function() function() end end", 0) == \
            len("function() function() end end")


class TestLineEditingActions:
    def test_duplicate_line_down(self, editor):
        editor.setPlainText("one\ntwo")
        cursor_in(editor, 1)
        editor.duplicate_line_down()
        assert lines(editor) == ["one", "one", "two"]
        assert editor.textCursor().blockNumber() == 1
        assert editor.textCursor().positionInBlock() == 1

    def test_duplicate_line_up(self, editor):
        editor.setPlainText("one\ntwo")
        cursor_in(editor, block_position(editor, 1, 1))
        editor.duplicate_line_up()
        assert lines(editor) == ["one", "two", "two"]
        assert editor.textCursor().blockNumber() == 2
        assert editor.textCursor().positionInBlock() == 1

    def test_duplicate_selection_down(self, editor):
        editor.setPlainText("a\nb\nc")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        editor.duplicate_line_down()
        assert lines(editor) == ["a", "b", "a", "b", "c"]
        assert editor.textCursor().hasSelection()

    def test_delete_line(self, editor):
        editor.setPlainText("a\nb\nc")
        cursor_in(editor, block_position(editor, 1, 1))
        editor.delete_line()
        assert lines(editor) == ["a", "c"]
        assert editor.textCursor().blockNumber() == 1

    def test_delete_last_line(self, editor):
        editor.setPlainText("a\nb")
        cursor_in(editor, block_position(editor, 1, 1))
        editor.delete_line()
        assert lines(editor) == ["a"]

    def test_delete_selection(self, editor):
        editor.setPlainText("a\nb\nc")
        cursor_in(editor, 0, block_position(editor, 1, 1))
        editor.delete_line()
        assert lines(editor) == ["c"]

    def test_go_to_line(self, editor, monkeypatch):
        editor.setPlainText("a\nb\nc")
        monkeypatch.setattr("src.ui.code_editor.QInputDialog.getInt", lambda *a, **k: (2, True))
        editor.go_to_line()
        assert editor.textCursor().blockNumber() == 1

    def test_find_next_opens_search_when_hidden(self, editor):
        editor.show()
        editor.find_next()
        assert editor.search_bar_is_visible() is True

    def test_show_completion_opens_popup(self, editor):
        editor.setPlainText("ma")
        cursor_in(editor, 2)
        editor.show_completion()
        assert editor._completer.popup().isVisible()


class TestOccurrenceHighlight:
    """Подсветка всех вхождений слова под курсором/выделенного слова."""

    @staticmethod
    def starts(editor: CodeEditor) -> list[int]:
        return [selection.cursor.selectionStart() for selection in editor._occurrence_selections]

    @staticmethod
    def highlighted_texts(editor: CodeEditor) -> list[str]:
        text = editor.toPlainText()
        return [
            text[selection.cursor.selectionStart():selection.cursor.selectionEnd()]
            for selection in editor._occurrence_selections
        ]

    def test_word_under_cursor_highlights_other_occurrences(self, editor):
        editor.setPlainText("cid = 1\nprint(cid)\nx = cid\n")
        cursor_in(editor, 0)
        # Слово под курсором подсвечивается наравне с остальными вхождениями —
        # как в VS Code; реального выделения у него нет, поэтому пропускать нечего.
        assert self.highlighted_texts(editor) == ["cid", "cid", "cid"]

    def test_selected_word_highlights_its_occurrences(self, editor):
        editor.setPlainText("alpha beta\nalpha gamma\nbeta alpha\n")
        cursor_in(editor, 0, 5)
        assert self.highlighted_texts(editor) == ["alpha", "alpha"]

    def test_whole_word_only_inside_other_identifiers(self, editor):
        editor.setPlainText("cid = 1\nlocal cid2 = 2\nlocal selectedTargetID = cid2 + cid\n")
        cursor_in(editor, 0)
        # `cid2` и `selectedTargetID` — другие идентификаторы, их не трогаем.
        assert self.highlighted_texts(editor) == ["cid", "cid"]

    def test_case_differences_are_not_highlighted(self, editor):
        editor.setPlainText("cid = 1\nCID = 2\nprint(cid)\n")
        cursor_in(editor, 0)
        assert self.highlighted_texts(editor) == ["cid", "cid"]

    def test_current_selection_is_not_duplicated(self, editor):
        editor.setPlainText("abc abc\n")
        cursor_in(editor, 0, 3)
        assert self.starts(editor) == [4]

    def test_no_highlight_for_long_or_multiline_selection(self, editor):
        editor.setPlainText("one two\nthree four\n")
        cursor_in(editor, 0, len("one two\nthree"))
        assert self.starts(editor) == []

    def test_single_character_word_is_not_highlighted(self, editor):
        editor.setPlainText("for i = 1, 3 do x = i end\n")
        cursor_in(editor, 5)
        assert self.starts(editor) == []

    def test_highlight_is_cleared_for_punctuation(self, editor):
        editor.setPlainText("a = (1)\nb = (2)\n")
        cursor_in(editor, 4)
        assert self.starts(editor) == []

    def test_occurrence_selections_do_not_erase_search_highlight(self, editor):
        editor.setPlainText("cid = 1\ncid = 2\n")
        search_selection = editor._current_line_selection()
        editor.set_search_selections([search_selection])
        cursor_in(editor, 0)
        editor._apply_extra_selections()
        # Текущая строка + совпадение поиска + вхождение — списки не затирают
        # друг друга (всё уходит в один setExtraSelections).
        assert len(editor.extraSelections()) == 1 + 1 + 2  # строка + поиск + два вхождения
