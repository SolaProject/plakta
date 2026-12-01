import os
import tempfile
import unittest
from unittest.mock import patch

from server_help import state
from server_help.parser import parse_markdown
from server_help.tui import Tui

SAMPLE = """## A

### S

- 可插入：`echo one` <!-- cmd -->
- 仅说明：`/etc/one`

## B

- 直接条目：Ctrl+a
"""

CONFIG = """## A

### S

**Config**

```conf
key value
```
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
            pick=True,
            on_read=lambda node: None,
        )

    def test_initial_view_is_collapsed_categories(self):
        self.assertEqual([n.title for n, _d in self.app._visible()], ["A", "B"])

    def test_node_icons(self):
        category = self.root.children[0]
        section = category.children[0]
        command_entry = section.children[0]
        info_entry = section.children[1]
        self.assertEqual(self.app._node_icon(category), "▶")
        self.app.expanded.add(category.id)
        self.assertEqual(self.app._node_icon(category), "▼")
        self.assertEqual(self.app._node_icon(command_entry), "$")
        self.assertEqual(self.app._node_icon(info_entry), "￭")

        empty_group_root = parse_markdown(CONFIG)
        empty_group = empty_group_root.children[0].children[0].children[0]
        self.assertEqual(self.app._node_icon(empty_group), "￭")

        group_root = parse_markdown(
            "## A\n\n### S\n\n**G**\n\n- x：`echo x` <!-- cmd -->\n"
        )
        group = group_root.children[0].children[0].children[0]
        self.assertEqual(self.app._node_icon(group), "￭")

    def test_enter_focuses_category(self):
        self.app._enter()
        self.assertEqual(self.app.focus.title, "A")
        self.assertEqual(self.app.cursor_id, self.app.focus.children[0].id)
        self.assertEqual(self.app.expanded, set())

    def test_right_expands_in_place(self):
        self.app._enter()  # focus A, cursor S
        self.app._right()
        titles = [n.title for n, _d in self.app._visible()]
        self.assertEqual(titles, ["S", "可插入：echo one", "仅说明：/etc/one"])

    def test_left_returns_to_parent_focus(self):
        self.app._enter()  # focus A
        self.app._left()
        self.assertIs(self.app.focus, self.root)
        self.assertEqual(self.app.cursor_id, self.root.children[0].id)

    def test_pick_returns_command(self):
        self.app._enter()  # focus A
        self.app._enter()  # focus S
        command = self.app._enter()  # first entry
        self.assertEqual(command, "echo one")

    def test_browse_command_enter_reads_full_text(self):
        app = Tui(
            self.root,
            state.state_path("123"),
            "hash",
            pick=False,
            on_read=lambda node: None,
        )
        app._enter()  # focus A
        app._enter()  # focus S, cursor command entry
        entry = app._cursor_node()
        with patch.object(app, "_read_node") as read:
            self.assertIsNone(app._enter())
        read.assert_called_once_with(entry)

    def test_backspace_returns_to_parent_focus(self):
        self.app._enter()  # focus A
        self.app._handle_nav("\x7f")
        self.assertIs(self.app.focus, self.root)
        self.assertEqual(self.app.cursor_id, self.root.children[0].id)

    def test_backspace_in_search_edits_query(self):
        self.app._start_search()
        self.app.query = "abc"
        self.app._handle_search("\x7f")
        self.assertEqual(self.app.query, "ab")
        self.assertEqual(self.app.mode, "search")

    def test_pick_non_command_entry_sets_notice(self):
        self.app._enter()  # focus A
        self.app._enter()  # focus S
        self.app._move(1)  # second entry
        self.assertIsNone(self.app._enter())
        self.assertIn("没有可插入命令", self.app.notice)

    def test_pick_config_group_does_not_open_page(self):
        root = parse_markdown(CONFIG)
        app = Tui(root, state.state_path("123"), "hash", True, lambda n: None)
        app._enter()  # focus A
        app._enter()  # focus S
        self.assertIsNone(app._enter())  # Config group
        self.assertIn("没有可插入命令", app.notice)

    def test_search_is_case_insensitive_and_selects_node(self):
        self.app._start_search()
        self.app.query = "ECHO"
        self.app._update_search()
        self.assertTrue(self.app.results)
        self.app._search_select()
        self.assertEqual(self.app.mode, "nav")
        self.assertIn("已定位", self.app.notice)

    def test_root_resets_focus_and_expansion(self):
        self.app._enter()
        self.app._right()
        self.app._root()
        self.assertIs(self.app.focus, self.root)
        self.assertEqual(self.app.expanded, set())
        self.assertEqual(self.app.cursor_id, self.root.children[0].id)


if __name__ == "__main__":
    unittest.main()
