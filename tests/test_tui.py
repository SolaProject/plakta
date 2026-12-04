import curses
import os
import tempfile
import unittest
from unittest.mock import patch

import plakta as state
from plakta import (
    MOUSE_WHEEL_DOWN,
    MOUSE_WHEEL_UP,
    AppConfig,
    PreviewStyle,
    StyleConfig,
    Tui,
    default_expanded,
    editor_argv,
    editor_argv_for,
    parse_markdown,
    parse_markdown_documents,
)

SINGLE_CLICK = getattr(curses, "BUTTON1_CLICKED", 0)

SAMPLE = """## A

### S

- 可插入：`echo one` <!-- cmd -->
- 仅说明：`/etc/one`

**G**

- 可插入二：`echo two` <!-- cmd -->

## B

- 直接条目：Ctrl+a
- 可插入三：`echo three` <!-- cmd -->

## C

- 只有说明：`/etc/c`
"""

DOC = """# Doc

## Cat

### Sec

- cmd: `echo doc` <!-- cmd -->
"""

LONG = """## A

- 命令 0：`echo 0` <!-- cmd -->
- 命令 1：`echo 1` <!-- cmd -->
- 命令 2：`echo 2` <!-- cmd -->
- 命令 3：`echo 3` <!-- cmd -->
- 命令 4：`echo 4` <!-- cmd -->
- 命令 5：`echo 5` <!-- cmd -->
- 命令 6：`echo 6` <!-- cmd -->
- 命令 7：`echo 7` <!-- cmd -->
- 命令 8：`echo 8` <!-- cmd -->
- 命令 9：`echo 9` <!-- cmd -->
- 命令 10：`echo 10` <!-- cmd -->
- 命令 11：`echo 11` <!-- cmd -->
- 命令 12：`echo 12` <!-- cmd -->
- 命令 13：`echo 13` <!-- cmd -->
- 命令 14：`echo 14` <!-- cmd -->
- 命令 15：`echo 15` <!-- cmd -->
- 命令 16：`echo 16` <!-- cmd -->
- 命令 17：`echo 17` <!-- cmd -->
- 命令 18：`echo 18` <!-- cmd -->
- 命令 19：`echo 19` <!-- cmd -->
"""


class TuiLogicTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.root = parse_markdown(SAMPLE)
        self.app = Tui(
            self.root,
            state.state_path("123"),
            "hash",
        )

    def _make(self, text):
        root = parse_markdown(text)
        app = Tui(root, state.state_path("123"), "hash")
        app._ensure_content()
        return app

    def test_initial_view_is_collapsed_categories(self):
        self.assertEqual([n.title for n, _d in self.app._visible()], ["A", "B", "C"])
        self.assertEqual(self.app.expanded, set())

    def test_product_signature_is_dim_at_bottom_right(self):
        calls = []
        self.app._safe = (
            lambda y, x, text, attr=0, max_cells=None:
            calls.append((y, x, text, attr, max_cells))
        )
        self.app._draw_signature(10, 60)
        self.assertIn((9, 53, "plakta", curses.A_DIM, 6), calls)
        self.assertEqual(self.app._footer_text_width(60), 51)

    def test_left_selection_drives_right_content(self):
        self.app._ensure_content()
        self.assertEqual(self.app._selected_node().title, "A")
        self.assertEqual(len(self.app.command_ids), 2)
        self.assertEqual(self.app.selected_command_id, self.app.command_ids[0])

        self.app._move_left(1)
        self.assertEqual(self.app._selected_node().title, "B")
        self.assertEqual(len(self.app.command_ids), 1)
        self.assertEqual(self.app.selected_command_id, self.app.command_ids[0])

    def test_command_movement_skips_notes_and_groups(self):
        app = self._make(SAMPLE)
        app.pane = "right"
        app.selected_command_id = app.command_ids[0]
        app._move_command(1)
        one = self.root.children[0].children[0].children[0]
        two = self.root.children[0].children[0].children[2].children[0]
        self.assertEqual(app.selected_command_id, two.id)
        self.assertNotEqual(app.selected_command_id, one.id)

    def test_multiline_command_block_is_one_selection_and_inserts_whole_body(self):
        app = self._make(
            "## A\n\n"
            "- inline: `echo one` <!-- cmd -->\n\n"
            "```bash:cmd\n"
            "echo two\n"
            "  echo three\n"
            "```\n\n"
            "```bash\n"
            "echo plain\n"
            "```\n"
        )
        self.assertEqual(len(app.command_ids), 2)
        block = next(
            node for node in app.root.walk() if node.command_block
        )
        self.assertEqual(
            app.command_ids,
            [app.command_ids[0], block.id],
        )
        app.selected_command_id = block.id
        self.assertEqual(
            app._insert_selected(),
            "echo two\n  echo three",
        )
        self.assertIn(block.id, app.command_ids)

    def test_command_text_is_accented_but_inline_code_is_body_text(self):
        app = self._make(SAMPLE)
        self.assertEqual(app._style_attr("inline"), app.inline_attr)
        self.assertEqual(app._style_attr("code"), app.inline_attr)
        self.assertEqual(app._style_attr("command"), app.command_attr)
        self.assertEqual(
            app._style_attr("command_inline"), app.command_attr
        )
        self.assertEqual(
            app._style_attr("inline", True), app.selected_attr
        )
        self.assertEqual(
            app._style_attr("code", True), app.selected_attr
        )
        self.assertEqual(
            app._style_attr("command", True), app.selected_command_attr
        )
        self.assertEqual(
            app._style_attr("command_inline", True),
            app.selected_command_attr,
        )

    def test_command_bold_option_controls_marker_and_code(self):
        config = AppConfig(
            style=StyleConfig(preview=PreviewStyle(command_bold=False))
        )
        app = Tui(
            parse_markdown(SAMPLE),
            state.state_path("123"),
            "hash",
            config=config,
        )
        self.assertEqual(app.command_attr, app.accent_attr)
        self.assertEqual(app.selected_command_attr, app.selected_accent_attr)

    def test_page_scroll_does_not_change_selected_command(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app.pane = "right"
        selected = app.selected_command_id
        app._page_content(1)
        self.assertGreater(app.scroll_offset, 0)
        self.assertEqual(app.selected_command_id, selected)
        app._page_content(-1)
        self.assertEqual(app.selected_command_id, selected)

    def test_tab_toggles_pane(self):
        self.assertEqual(self.app.pane, "left")
        self.app._toggle_pane()
        self.assertEqual(self.app.pane, "right")
        self.app._toggle_pane()
        self.assertEqual(self.app.pane, "left")

    def test_tab_to_right_keeps_initial_preview_position(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        app.scroll_offset = 0
        app._toggle_pane()
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.scroll_offset, 0)
        # Only an explicit command move scrolls to the selected command.
        app._move_command(10)
        self.assertGreater(app.scroll_offset, 0)

    def test_enter_switches_to_preview_without_expanding(self):
        self.app.handle("\r")
        self.assertEqual(self.app.pane, "right")
        self.assertEqual(self.app._selected_node().title, "A")
        self.assertNotIn(self.root.children[0].id, self.app.expanded)

    def test_left_arrow_in_preview_returns_to_outline(self):
        self.app.pane = "right"
        self.app.handle(curses.KEY_LEFT)
        self.assertEqual(self.app.pane, "left")
        self.assertEqual(self.app._selected_node().title, "A")

    def test_backspace_returns_to_parent_heading(self):
        self.app._expand_node()
        self.app._move_left(1)  # S
        self.app._back_left()
        self.assertEqual(self.app._selected_node().title, "A")

    def test_left_arrow_collapses_selected_expanded_category(self):
        self.app._expand_node()
        self.app._move_left(1)  # S
        self.app._back_left()  # cursor back on A
        self.app._collapse_or_parent()  # collapse A
        self.assertNotIn(self.root.children[0].id, self.app.expanded)
        self.assertEqual(self.app._selected_node().title, "A")

    def test_right_arrow_expands_collapsed_category(self):
        self.app._expand_node()
        self.assertIn(self.root.children[0].id, self.app.expanded)
        self.assertEqual(self.app.pane, "left")
        self.assertEqual(self.app._selected_node().title, "A")

    def test_right_arrow_on_expanded_category_is_noop(self):
        self.app.expanded = {self.root.children[0].id}
        self.app.pane = "left"
        self.app._expand_node()
        self.assertEqual(self.app.expanded, {self.root.children[0].id})
        self.assertEqual(self.app.pane, "left")
        self.assertEqual(self.app._selected_node().title, "A")

    def test_right_arrow_on_leaf_switches_focus_without_resetting_right(self):
        self.app._move_left(1)  # B has no heading children
        command = self.app.selected_command_id
        self.app.scroll_offset = 2
        self.app.pane = "left"
        self.app._expand_node()
        self.assertEqual(self.app.pane, "right")
        self.assertEqual(self.app._selected_node().title, "B")
        self.assertEqual(self.app.selected_command_id, command)
        self.assertEqual(self.app.scroll_offset, 2)

    def test_expand_all_and_collapse_all_shortcuts(self):
        self.app.handle("\x01")  # Ctrl+A
        self.assertIn(self.root.children[0].id, self.app.expanded)
        self.app.handle("\x05")  # Ctrl+E
        self.assertEqual(self.app.expanded, set())

    def test_expand_all_keeps_selection_and_preview_state(self):
        root = parse_markdown_documents([("doc", DOC)])
        app = Tui(root, state.state_path("123"), "hash")
        wrapper = root.children[0]
        category = wrapper.children[0]
        section = category.children[0]
        command = section.children[0]
        app.expanded = {wrapper.id, category.id}
        app.cursor_id = section.id
        app.content_node_id = None
        app._ensure_content()
        app.pane = "right"
        app.selected_command_id = command.id
        app.scroll_offset = 2
        app._expand_all_outline()
        app._ensure_content()
        self.assertEqual(app.expanded, {wrapper.id, category.id})
        self.assertEqual(app.cursor_id, section.id)
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, command.id)
        self.assertEqual(app.scroll_offset, 2)

    def test_collapse_all_moves_hidden_cursor_to_visible_parent(self):
        root = parse_markdown_documents([("doc", DOC)])
        app = Tui(root, state.state_path("123"), "hash")
        wrapper = root.children[0]
        category = wrapper.children[0]
        section = category.children[0]
        command = section.children[0]
        app.expanded = {wrapper.id, category.id}
        app.cursor_id = section.id
        app.content_node_id = None
        app._ensure_content()
        app.pane = "right"
        app.selected_command_id = command.id
        app.scroll_offset = 2
        app._collapse_all_outline()
        app._ensure_content()
        self.assertEqual(app.expanded, set())
        self.assertEqual(app.cursor_id, wrapper.id)
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, command.id)
        self.assertEqual(app.scroll_offset, 2)

    def test_reset_outline_restores_default_without_touching_preview(self):
        root = parse_markdown_documents([("doc", DOC)])
        app = Tui(root, state.state_path("123"), "hash")
        wrapper = root.children[0]
        category = wrapper.children[0]
        section = category.children[0]
        command = section.children[0]
        app.expanded = {wrapper.id, category.id}
        app.cursor_id = section.id
        app.content_node_id = None
        app._ensure_content()
        app.pane = "right"
        app.selected_command_id = command.id
        app.scroll_offset = 2
        app._reset_outline()
        app._ensure_content()
        self.assertEqual(app.expanded, default_expanded(root))
        self.assertEqual(app.expanded, {wrapper.id})
        self.assertEqual(app.cursor_id, category.id)
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, command.id)
        self.assertEqual(app.scroll_offset, 2)

    def test_enter_returns_selected_command(self):
        self.app._toggle_pane()
        self.assertEqual(self.app._insert_selected(), "echo one")

    def test_category_without_commands_reports_notice(self):
        self.app._move_left(2)  # C
        self.app._toggle_pane()
        self.assertEqual(self.app.command_ids, [])
        self.assertIsNone(self.app._insert_selected())
        self.assertIn("No output", self.app.notice)

    def test_directory_search_only_returns_headings_with_paths(self):
        self.app._start_search()
        self.assertEqual(self.app.search_scope, "dir")
        self.app.search_query = "S"
        self.app._update_search_results()
        self.assertTrue(self.app.search_results)
        self.assertIn(
            "A / S", [result.text for result in self.app.search_results]
        )
        heading_ids = {
            node.id
            for node in self.root.walk()
            if node.kind in ("category", "section")
        }
        self.assertTrue(
            all(
                result.node_id in heading_ids
                for result in self.app.search_results
            )
        )

    def test_directory_search_jumps_to_heading(self):
        self.app._start_search()
        self.app.search_query = "S"
        self.app._update_search_results()
        self.app.search_result_index = next(
            index
            for index, result in enumerate(self.app.search_results)
            if result.text == "A / S"
        )
        self.app._apply_search_result()
        self.assertEqual(self.app.mode, "nav")
        self.assertEqual(self.app.pane, "left")
        self.assertEqual(self.app._selected_node().title, "S")
        self.assertIn(self.root.children[0].id, self.app.expanded)

    def test_page_search_searches_full_current_content(self):
        app = self._make(LONG)
        app.pane = "right"
        app._start_search()
        self.assertEqual(app.search_scope, "page")
        app.search_query = "echo 19"
        app._update_search_results()
        self.assertTrue(app.search_results)
        result = app.search_results[0]
        self.assertEqual(result.command_id, app.command_ids[-1])
        self.assertGreater(result.line_index, 0)

        app._apply_search_result()
        self.assertEqual(app.mode, "nav")
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, result.command_id)
        rows = app._layout().inner_rows
        self.assertGreaterEqual(result.line_index, app.scroll_offset)
        self.assertLess(
            result.line_index, app.scroll_offset + rows
        )

    def test_page_search_can_locate_non_command_text(self):
        app = self._make(SAMPLE)
        app.pane = "right"
        app._start_search()
        app.search_query = "/etc/one"
        app._update_search_results()
        self.assertTrue(app.search_results)
        result = app.search_results[0]
        self.assertIsNone(result.command_id)
        selected = app.selected_command_id
        app._apply_search_result()
        self.assertEqual(app.selected_command_id, selected)

    def test_search_cancel_restores_navigation_state(self):
        app = self._make(LONG)
        app.cursor_id = app.root.children[0].id
        app.expanded = {app.root.children[0].id}
        app.pane = "right"
        app.selected_command_id = app.command_ids[3]
        app.scroll_offset = 5
        app.left_offset = 1
        snapshot_command = app.selected_command_id

        app._start_search()
        app.search_query = "echo 1"
        app._update_search_results()
        self.assertEqual(app.mode, "search")
        app._cancel_search()

        self.assertEqual(app.mode, "nav")
        self.assertEqual(app.cursor_id, app.root.children[0].id)
        self.assertIn(app.root.children[0].id, app.expanded)
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, snapshot_command)
        self.assertEqual(app.scroll_offset, 5)
        self.assertEqual(app.left_offset, 1)

    def test_search_does_not_mutate_state_while_typing(self):
        app = self._make(LONG)
        app.pane = "right"
        app.selected_command_id = app.command_ids[2]
        app.scroll_offset = 4
        command = app.selected_command_id
        app._start_search()
        for char in "echo":
            app._handle_search(char)
        self.assertEqual(app.selected_command_id, command)
        self.assertEqual(app.scroll_offset, 4)
        self.assertEqual(app.mode, "search")

    def test_search_backspace_edits_query(self):
        self.app._start_search()
        self.app.search_query = "abc"
        self.app._update_search_results()
        self.app._handle_search("\x7f")
        self.assertEqual(self.app.search_query, "ab")
        self.assertEqual(self.app.mode, "search")

    def test_search_ctrl_u_clears_query(self):
        self.app._start_search()
        self.app.search_query = "S"
        self.app._update_search_results()
        self.assertTrue(self.app.search_results)
        self.app._handle_search("\x15")
        self.assertEqual(self.app.search_query, "")
        self.assertEqual(self.app.search_results, [])

    def test_search_scope_is_fixed_at_entry(self):
        self.app.pane = "left"
        self.app._start_search()
        self.assertEqual(self.app.search_scope, "dir")
        self.app.pane = "right"  # simulate an external change; scope must stay
        self.app.search_query = "S"
        self.app._update_search_results()
        self.assertTrue(self.app.search_results)
        self.assertTrue(
            all(result.node_id for result in self.app.search_results)
        )
        self.assertEqual(self.app.search_scope, "dir")

    def test_enter_from_search_does_not_insert_command(self):
        app = self._make(LONG)
        app.pane = "right"
        app._start_search()
        app.search_query = "echo 19"
        app._update_search_results()
        self.assertIsNone(app._handle_search("\r"))
        self.assertEqual(app.mode, "nav")
        self.assertIsNotNone(app.selected_command_id)

    def test_mouse_click_selects_left_heading(self):
        self.app._ensure_content()
        layout = self.app._layout()
        with patch("curses.getmouse", return_value=(0, 1, layout.inner_top + 1, 0, SINGLE_CLICK)):
            self.app._handle_mouse()
        self.assertEqual(self.app._selected_node().title, "B")
        self.assertEqual(self.app.pane, "left")

    def test_click_empty_left_area_still_focuses_left(self):
        self.app.pane = "right"
        layout = self.app._layout()
        with patch(
            "curses.getmouse",
            return_value=(0, 1, layout.inner_bottom, 0, SINGLE_CLICK),
        ):
            self.app._handle_mouse()
        self.assertEqual(self.app.pane, "left")

    def test_click_empty_right_area_still_focuses_right(self):
        self.app.pane = "left"
        layout = self.app._layout()
        with patch(
            "curses.getmouse",
            return_value=(
                0,
                layout.right_x + 2,
                layout.inner_bottom,
                0,
                SINGLE_CLICK,
            ),
        ):
            self.app._handle_mouse()
        self.assertEqual(self.app.pane, "right")
        self.assertIn("Focus", self.app.notice)

    def test_double_click_still_focuses_right_pane(self):
        self.app.pane = "left"
        layout = self.app._layout()
        double = getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
        with patch(
            "curses.getmouse",
            return_value=(
                0,
                layout.right_x + 2,
                layout.inner_bottom,
                0,
                double,
            ),
        ):
            self.app._handle_mouse()
        self.assertEqual(self.app.pane, "right")

    def test_double_click_toggles_outline_heading(self):
        layout = self.app._layout()
        double = getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
        event = (0, 6, layout.inner_top, 0, double)
        with patch("curses.getmouse", return_value=event):
            self.app._handle_mouse()
        self.assertIn(self.root.children[0].id, self.app.expanded)
        self.assertEqual(self.app.pane, "left")
        with patch("curses.getmouse", return_value=event):
            self.app._handle_mouse()
        self.assertNotIn(self.root.children[0].id, self.app.expanded)

    def test_icon_click_toggles_outline_heading(self):
        layout = self.app._layout()
        single = getattr(curses, "BUTTON1_CLICKED", 0)
        event = (0, layout.left_x + 2, layout.inner_top, 0, single)
        with patch("curses.getmouse", return_value=event):
            self.app._handle_mouse()
        self.assertIn(self.root.children[0].id, self.app.expanded)
        with patch("curses.getmouse", return_value=event):
            self.app._handle_mouse()
        self.assertNotIn(self.root.children[0].id, self.app.expanded)

    def test_title_single_click_does_not_toggle_outline(self):
        layout = self.app._layout()
        single = getattr(curses, "BUTTON1_CLICKED", 0)
        event = (0, 6, layout.inner_top, 0, single)
        with patch("curses.getmouse", return_value=event):
            self.app._handle_mouse()
        self.assertNotIn(self.root.children[0].id, self.app.expanded)
        self.assertEqual(self.app.pane, "left")

    def test_double_click_command_returns_it_like_enter(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        line_index = next(
            index
            for index, line in enumerate(app.content_lines)
            if line.command_id
        )
        expected = next(
            line.command_id
            for line in app.content_lines
            if line.command_id
        )
        command = next(
            node.command
            for node in app.root.walk()
            if node.id == expected
        )
        double = getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
        with patch(
            "curses.getmouse",
            return_value=(
                0,
                layout.right_x + 2,
                layout.inner_top + line_index,
                0,
                double,
            ),
        ):
            self.assertEqual(app._handle_mouse(), command)

    def test_double_click_non_command_returns_none(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        line_index = next(
            index
            for index, line in enumerate(app.content_lines)
            if line.command_id is None
        )
        double = getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
        with patch(
            "curses.getmouse",
            return_value=(
                0,
                layout.right_x + 2,
                layout.inner_top + line_index,
                0,
                double,
            ),
        ):
            self.assertIsNone(app._handle_mouse())
        self.assertEqual(app.pane, "right")

    def test_sgr_double_click_command_returns_command(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        line_index = next(
            index
            for index, line in enumerate(app.content_lines)
            if line.command_id
        )
        command_id = app.content_lines[line_index].command_id
        command = next(
            node.command
            for node in app.root.walk()
            if node.id == command_id
        )
        x = layout.right_x + 3
        y = layout.inner_top + line_index + 1
        press = "[<0;{0};{1}M".format(x, y)
        release = "[<0;{0};{1}m".format(x, y)
        result = None
        for sequence in (press, release, press, release):
            with patch.object(
                app, "_read_escape_sequence", return_value=sequence
            ):
                result = app._handle_escape()
        self.assertEqual(result, command)

    def test_sgr_double_click_toggles_outline_heading(self):
        layout = self.app._layout()
        x = 6
        y = layout.inner_top
        press = "[<0;{0};{1}M".format(x + 1, y + 1)
        release = "[<0;{0};{1}m".format(x + 1, y + 1)
        for sequence in (press, release, press, release):
            with patch.object(
                self.app, "_read_escape_sequence", return_value=sequence
            ):
                self.app._handle_escape()
        self.assertIn(self.root.children[0].id, self.app.expanded)
        self.assertEqual(self.app.pane, "left")

    def test_mouse_click_selects_right_command(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        line_index = next(
            index
            for index, line in enumerate(app.content_lines)
            if line.command_id
        )
        x = layout.right_x + 2
        y = layout.inner_top + line_index
        expected = app.content_lines[line_index].command_id
        with patch("curses.getmouse", return_value=(0, x, y, 0, SINGLE_CLICK)):
            app._handle_mouse()
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, expected)

    def test_native_click_uses_press_position_on_release_drift(self):
        app = self.app
        app.pane = "left"
        app._ensure_content()
        layout = app._layout()
        visible = app._visible()
        titles = [node.title for node, _depth in visible]
        index_a = titles.index("A") - app.left_offset
        index_b = titles.index("B") - app.left_offset
        x = layout.left_x + 2
        pressed = getattr(curses, "BUTTON1_PRESSED", 0)
        released = getattr(curses, "BUTTON1_RELEASED", 0)
        with patch(
            "curses.getmouse",
            return_value=(0, x, layout.inner_top + index_b, 0, pressed),
        ):
            app._handle_mouse()
        with patch(
            "curses.getmouse",
            return_value=(0, x, layout.inner_top + index_a, 0, released),
        ):
            app._handle_mouse()
        self.assertEqual(app.pane, "left")
        self.assertEqual(app._selected_node().title, "B")

    def test_native_drag_does_not_change_selection(self):
        app = self.app
        app.pane = "left"
        app._ensure_content()
        layout = app._layout()
        visible = app._visible()
        titles = [node.title for node, _depth in visible]
        index_b = titles.index("B") - app.left_offset
        x = layout.left_x + 2
        before = app._selected_node().title
        pressed = getattr(curses, "BUTTON1_PRESSED", 0)
        released = getattr(curses, "BUTTON1_RELEASED", 0)
        with patch(
            "curses.getmouse",
            return_value=(0, x, layout.inner_top + index_b, 0, pressed),
        ):
            app._handle_mouse()
        with patch("curses.getmouse", side_effect=curses.error):
            app._handle_mouse()
        with patch(
            "curses.getmouse",
            return_value=(0, x, layout.inner_top, 0, released),
        ):
            app._handle_mouse()
        self.assertEqual(app._selected_node().title, before)

    def test_right_wheel_scrolls_without_changing_command(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        layout = app._layout()
        selected = app.selected_command_id
        x = layout.right_x + 2
        y = layout.inner_top
        with patch(
            "curses.getmouse",
            return_value=(0, x, y, 0, MOUSE_WHEEL_DOWN),
        ):
            app._handle_mouse()
        self.assertGreater(app.scroll_offset, 0)
        self.assertEqual(app.selected_command_id, selected)
        with patch(
            "curses.getmouse",
            return_value=(0, x, y, 0, MOUSE_WHEEL_UP),
        ):
            app._handle_mouse()
        self.assertEqual(app.selected_command_id, selected)

    def test_wheel_on_pane_border_still_scrolls(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        layout = app._layout()
        with patch(
            "curses.getmouse",
            return_value=(
                0,
                layout.right_x + 2,
                layout.top,
                0,
                MOUSE_WHEEL_DOWN,
            ),
        ):
            app._handle_mouse()
        self.assertGreater(app.scroll_offset, 0)

    def test_mouse_capture_can_be_toggled_for_native_copy(self):
        before = self.app.mouse_enabled
        with patch.object(self.app, "_write_tty"):
            self.app._toggle_mouse()
        self.assertNotEqual(self.app.mouse_enabled, before)
        self.assertIn("Mouse", self.app.notice)

    def test_mouse_enable_and_disable_send_separate_decset_sequences(self):
        written = []
        with patch.object(
            self.app, "_write_tty", side_effect=written.append
        ), patch("curses.mousemask"), patch("curses.mouseinterval"):
            self.app.mouse_enabled = True
            self.app._apply_mouse()
            self.app.mouse_enabled = False
            self.app._apply_mouse()
        self.assertIn(b"\x1b[?1006h\x1b[?1000h", written)
        self.assertIn(b"\x1b[?1006l\x1b[?1000l", written)

    def test_sgr_mouse_wheel_scrolls_instead_of_quitting(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        selected = app.selected_command_id
        with patch.object(
            app, "_read_escape_sequence", return_value="[<65;50;10M"
        ):
            app._handle_escape()
        self.assertFalse(app.quit)
        self.assertGreater(app.scroll_offset, 0)
        self.assertEqual(app.selected_command_id, selected)

    def test_urxvt_mouse_wheel_scrolls(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        selected = app.selected_command_id
        with patch.object(
            app, "_read_escape_sequence", return_value="[65;50;10M"
        ):
            app._handle_escape()
        self.assertFalse(app.quit)
        self.assertGreater(app.scroll_offset, 0)
        self.assertEqual(app.selected_command_id, selected)

    def test_wheel_with_motion_bit_still_scrolls(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        with patch.object(
            app, "_read_escape_sequence", return_value="[<97;50;10M"
        ):
            app._handle_escape()
        self.assertGreater(app.scroll_offset, 0)

    def test_raw_x10_mouse_wheel_scrolls(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        sequence = "[M" + chr(32 + 65) + chr(32 + 50) + chr(32 + 10)
        with patch.object(
            app, "_read_escape_sequence", return_value=sequence
        ):
            app._handle_escape()
        self.assertGreater(app.scroll_offset, 0)

    def test_raw_x10_click_focuses_right_pane(self):
        app = self._make(SAMPLE)
        app.pane = "left"
        sequence = "[M" + chr(32) + chr(32 + 60) + chr(32 + 10)
        with patch.object(
            app, "_read_escape_sequence", return_value=sequence
        ):
            app._handle_escape()
        self.assertEqual(app.pane, "right")

    def test_sgr_click_survives_small_pointer_motion(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        x = layout.right_x + 2
        y = layout.inner_bottom
        with patch.object(
            app, "_read_escape_sequence", return_value="[<0;{0};{1}M".format(x + 1, y + 1)
        ):
            app._handle_escape()
        with patch.object(
            app, "_read_escape_sequence", return_value="[<32;{0};{1}M".format(x + 2, y + 1)
        ):
            app._handle_escape()
        with patch.object(
            app, "_read_escape_sequence", return_value="[<0;{0};{1}m".format(x + 1, y + 1)
        ):
            app._handle_escape()
        self.assertEqual(app.pane, "right")

    def test_sgr_drag_keeps_mouse_enabled_and_cancels_click(self):
        app = self._make(SAMPLE)
        selected = app.selected_command_id
        with patch.object(
            app, "_read_escape_sequence", return_value="[<0;50;10M"
        ):
            app._handle_escape()
        with patch.object(
            app, "_read_escape_sequence", return_value="[<32;60;10M"
        ):
            app._handle_escape()
        self.assertFalse(app.quit)
        self.assertTrue(app.mouse_enabled)
        self.assertIsNone(app._pending_mouse_click)
        self.assertEqual(app.selected_command_id, selected)

    def test_unknown_escape_sequences_do_not_quit(self):
        app = self._make(SAMPLE)
        for sequence in ("[I", "[O", "[200~", "[?1;2c"):
            with patch.object(
                app, "_read_escape_sequence", return_value=sequence
            ):
                app._handle_escape()
            self.assertFalse(app.quit)
            self.assertEqual(app.mode, "nav")

    def test_sgr_click_selects_right_command(self):
        app = self._make(SAMPLE)
        layout = app._layout()
        command_lines = [
            index
            for index, line in enumerate(app.content_lines)
            if line.command_id
        ]
        line_index = command_lines[-1]
        expected = app.content_lines[line_index].command_id
        x = layout.right_x + 3
        y = layout.inner_top + line_index + 1
        with patch.object(
            app, "_read_escape_sequence", return_value="[<0;{0};{1}M".format(x, y)
        ):
            app._handle_escape()
        self.assertEqual(app.pane, "right")  # press focuses immediately
        with patch.object(
            app, "_read_escape_sequence", return_value="[<0;{0};{1}m".format(x, y)
        ):
            app._handle_escape()
        self.assertFalse(app.quit)
        self.assertEqual(app.pane, "right")
        self.assertEqual(app.selected_command_id, expected)

    def test_solitary_escape_still_quits_navigation(self):
        app = self._make(SAMPLE)
        with patch.object(app, "_read_escape_sequence", return_value=""):
            app._handle_escape()
        self.assertTrue(app.quit)

    def test_solitary_escape_returns_from_search(self):
        app = self._make(SAMPLE)
        app.mode = "search"
        with patch.object(app, "_read_escape_sequence", return_value=""):
            app._handle_escape()
        self.assertFalse(app.quit)
        self.assertEqual(app.mode, "nav")

    def test_saved_command_and_scroll_are_restored(self):
        app = self._make(LONG)
        app._screen_size = lambda: (12, 80)
        app._ensure_content()
        app.pane = "right"
        app._move_command(3)
        app._page_content(1)
        command = app.selected_command_id
        scroll = app.scroll_offset
        app._save()

        restored = Tui(
            app.root,
            app.state_path,
            "hash",
        )
        restored._screen_size = lambda: (12, 80)
        restored._ensure_content()
        self.assertEqual(restored.selected_command_id, command)
        self.assertEqual(restored.scroll_offset, scroll)
        self.assertEqual(restored.pane, "right")


class EditFeatureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def _write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _root(self, documents):
        paths = [self._write(name, text) for name, text in documents]
        root = parse_markdown_documents(
            [(os.path.splitext(name)[0], text) for name, text in documents],
            paths,
        )
        return root, paths

    def _app(self, documents):
        root, paths = self._root(documents)

        def reload_documents():
            texts = []
            for path in paths:
                with open(path, encoding="utf-8") as handle:
                    texts.append(handle.read())
            new_root = parse_markdown_documents(
                [
                    (os.path.splitext(os.path.basename(path))[0], text)
                    for path, text in zip(paths, texts)
                ],
                paths,
            )
            return new_root, "edited-hash"

        app = Tui(root, state.state_path("123"), "hash", reload_documents)
        app._ensure_content()
        return app, root, paths

    def test_editor_defaults_to_vim_and_honors_editor(self):
        with patch.dict(os.environ, {"EDITOR": ""}):
            self.assertEqual(editor_argv(), ["vim"])
        with patch.dict(os.environ, {"EDITOR": "nano -w"}):
            self.assertEqual(editor_argv(), ["nano", "-w"])

    def test_vim_editors_receive_the_source_line(self):
        with patch.dict(os.environ, {"EDITOR": "vim -u NONE"}):
            self.assertEqual(
                editor_argv_for("/tmp/doc.md", 12),
                ["vim", "-u", "NONE", "+12", "/tmp/doc.md"],
            )
        with patch.dict(os.environ, {"EDITOR": "/usr/bin/nvim"}):
            self.assertEqual(
                editor_argv_for("/tmp/doc.md", 3),
                ["/usr/bin/nvim", "+3", "/tmp/doc.md"],
            )
        with patch.dict(os.environ, {"EDITOR": "nano"}):
            self.assertEqual(
                editor_argv_for("/tmp/doc.md", 3),
                ["nano", "/tmp/doc.md"],
            )

    def test_e_in_outline_opens_the_selected_documents_file(self):
        app, root, paths = self._app(
            [
                ("one.md", "# One\n\n## Cat\n\n- c: `echo one` <!-- cmd -->\n"),
                ("two.md", "# Two\n\n## Cat\n\n- c: `echo two` <!-- cmd -->\n"),
            ]
        )
        app.cursor_id = root.children[1].children[0].id
        calls = []

        def fake_run(argv, check=False):
            calls.append(argv)
            return type("Result", (), {"returncode": 0})()

        with patch("plakta.subprocess.run", side_effect=fake_run):
            with patch.object(app, "_suspend_ui"):
                with patch.object(app, "_resume_ui"):
                    app.handle("e")

        self.assertEqual(calls, [["vim", "+3", paths[1]]])

    def test_e_in_preview_opens_the_content_documents_file(self):
        app, root, paths = self._app(
            [
                ("one.md", "# One\n\n## Cat\n\n- c: `echo one` <!-- cmd -->\n"),
                ("two.md", "# Two\n\n## Cat\n\n- c: `echo two` <!-- cmd -->\n"),
            ]
        )
        app._select_heading(root.children[1])
        app.pane = "right"
        calls = []

        def fake_run(argv, check=False):
            calls.append(argv)
            return type("Result", (), {"returncode": 0})()

        with patch("plakta.subprocess.run", side_effect=fake_run):
            with patch.object(app, "_suspend_ui"):
                with patch.object(app, "_resume_ui"):
                    app._edit_current_document()

        self.assertEqual(calls, [["vim", "+5", paths[1]]])

    def test_edit_restores_focus_selection_command_and_expansion(self):
        text = (
            "# Doc\n\n## Cat\n\n### Sec\n\n"
            "- one: `echo one` <!-- cmd -->\n"
            "- two: `echo two` <!-- cmd -->\n"
        )
        app, root, _paths = self._app([("doc.md", text)])
        document = root.children[0]
        category = document.children[0]
        section = category.children[0]
        app.expanded = {document.id, category.id}
        app._select_heading(section)
        app.selected_command_id = app.command_ids[1]
        app.pane = "right"
        app.scroll_offset = 0
        snapshot = app._snapshot_for_edit()

        new_text = text.replace(
            "- one: `echo one` <!-- cmd -->\n",
            "- zero: `echo zero` <!-- cmd -->\n"
            "- one: `echo one` <!-- cmd -->\n",
        )
        new_root, _new_paths = self._root([("doc.md", new_text)])
        app._restore_after_edit(snapshot, new_root, "new-hash")

        new_document = new_root.children[0]
        new_category = new_document.children[0]
        self.assertEqual(app.pane, "right")
        self.assertEqual(app._selected_node().title, "Sec")
        self.assertIn(new_document.id, app.expanded)
        self.assertIn(new_category.id, app.expanded)
        command = next(
            node
            for node in new_root.walk()
            if node.id == app.selected_command_id
        )
        self.assertEqual(command.command, "echo two")

    def test_changed_heading_falls_back_to_the_documents_top_level(self):
        app, root, _paths = self._app(
            [("doc.md", "# Doc\n\n## Old Cat\n\n- c: `echo old` <!-- cmd -->\n")]
        )
        app._select_heading(root.children[0].children[0])
        snapshot = app._snapshot_for_edit()

        new_root, _new_paths = self._root(
            [("doc.md", "# Doc\n\n## New Cat\n\n- c: `echo new` <!-- cmd -->\n")]
        )
        app._restore_after_edit(snapshot, new_root, "new-hash")

        selected = app._selected_node()
        self.assertTrue(selected.is_document)
        self.assertEqual(selected.title, "Doc")

    def test_editor_save_reloads_parsed_content_and_preserves_position(self):
        old_text = "# Doc\n\n## Cat\n\n- c: `echo old` <!-- cmd -->\n"
        new_text = (
            "# Doc\n\n## Cat\n\n"
            "- c: `echo changed` <!-- cmd -->\n"
            "- d: `echo extra` <!-- cmd -->\n"
        )
        app, root, paths = self._app([("doc.md", old_text)])
        app._select_heading(root.children[0].children[0])
        app.pane = "right"
        snapshot = app._snapshot_for_edit()

        def fake_run(argv, check=False):
            with open(argv[-1], "w", encoding="utf-8") as handle:
                handle.write(new_text)
            return type("Result", (), {"returncode": 0})()

        with patch("plakta.subprocess.run", side_effect=fake_run):
            with patch.object(app, "_suspend_ui"):
                with patch.object(app, "_resume_ui"):
                    app._edit_current_document()

        self.assertEqual(snapshot.cursor_id, app.cursor_id)
        self.assertEqual(app.pane, "right")
        commands = [
            node.command for node in app.root.walk() if node.command
        ]
        self.assertEqual(commands, ["echo changed", "echo extra"])
        self.assertIsNot(app.root, root)

    def test_editor_failure_still_resumes_and_keeps_the_tree(self):
        app, root, _paths = self._app(
            [("doc.md", "# Doc\n\n## Cat\n\n- c: `echo one` <!-- cmd -->\n")]
        )
        with patch("plakta.subprocess.run", side_effect=FileNotFoundError("missing")):
            with patch.object(app, "_suspend_ui") as suspend:
                with patch.object(app, "_resume_ui") as resume:
                    app._edit_current_document()
        suspend.assert_called_once_with()
        resume.assert_called_once_with()
        self.assertIs(app.root, root)
        self.assertIn("Could not start editor", app.notice)


if __name__ == "__main__":
    unittest.main()
