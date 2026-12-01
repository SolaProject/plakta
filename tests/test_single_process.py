import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from server_help import cli, state
from server_help.parser import parse_markdown

SAMPLE = """## A

### S

- 可插入：`echo one` <!-- cmd -->
- 仅说明：`/etc/one`

## B

- 直接条目：Ctrl+a
"""


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        self.assertEqual(cli._parse_version("0.44.1 (abc)"), (0, 44, 1))
        self.assertEqual(cli._parse_version("fzf 0.75.0"), (0, 75, 0))
        self.assertIsNone(cli._parse_version("unknown"))

    def test_transform_threshold(self):
        self.assertFalse(cli._supports_single_process((0, 44, 1)))
        self.assertTrue(cli._supports_single_process((0, 45, 0)))
        self.assertTrue(cli._supports_single_process((0, 75, 0)))
        self.assertFalse(cli._supports_single_process(None))


class SingleProcessHelperTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.category = self.root.children[0]
        self.section = self.category.children[0]
        self.entry = self.section.children[0]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def run_action(self, action, node, pick=False):
        out = io.StringIO()
        with redirect_stdout(out):
            cli._handle_fzf_action(
                self.root, "hash", "123", pick, action, node.id if node else ""
            )
        return out.getvalue().strip()

    def test_right_outputs_reload_with_position(self):
        action = self.run_action("right", self.category)
        self.assertTrue(action.startswith("clear-query+reload-sync(cat "))
        self.assertIn(")+pos(1)", action)
        self.assertIn("change-header(位置:", action)
        data = json.loads(state.state_path("123").read_text(encoding="utf-8"))
        self.assertIn(self.category.id, data["expanded"])

    def test_enter_focuses_and_positions_first_child(self):
        action = self.run_action("enter", self.category)
        self.assertIn("+pos(1)", action)
        data = json.loads(state.state_path("123").read_text(encoding="utf-8"))
        self.assertEqual(data["focus"], self.category.id)
        self.assertEqual(data["cursor"], self.section.id)
        self.assertEqual(data["expanded"], [])

    def test_left_returns_to_parent_focus(self):
        # Enter A, then enter S, then left from an entry should go back to S.
        self.run_action("enter", self.category)
        self.run_action("enter", self.section)
        action = self.run_action("left", self.entry)
        self.assertIn("+pos(1)", action)
        data = json.loads(state.state_path("123").read_text(encoding="utf-8"))
        self.assertEqual(data["focus"], self.category.id)
        self.assertEqual(data["cursor"], self.section.id)

    def test_pick_command_writes_result_and_accepts(self):
        action = self.run_action("enter", self.entry, pick=True)
        self.assertEqual(action, "accept")
        result = json.loads(
            state.session_result_path("123").read_text(encoding="utf-8")
        )
        self.assertEqual(result["action"], "pick")
        self.assertEqual(result["command"], "echo one")

    def test_esc_writes_quit_result(self):
        action = self.run_action("esc", self.category)
        self.assertEqual(action, "abort")
        result = json.loads(
            state.session_result_path("123").read_text(encoding="utf-8")
        )
        self.assertEqual(result["action"], "quit")

    def test_ctrl_o_writes_read_result(self):
        action = self.run_action("ctrl-o", self.entry)
        self.assertEqual(action, "abort")
        result = json.loads(
            state.session_result_path("123").read_text(encoding="utf-8")
        )
        self.assertEqual(result, {"action": "read", "node": self.entry.id})

    def test_enter_with_no_current_item_is_not_a_selection(self):
        out = io.StringIO()
        with redirect_stdout(out):
            cli._handle_fzf_action(
                self.root, "hash", "123", True, "enter", ""
            )
        self.assertIn("没有匹配项", out.getvalue())
        self.assertFalse(state.session_result_path("123").exists())

    def test_single_process_args_use_transform_bindings(self):
        args = cli._single_process_args(
            "header", False, "123", Path("help.md"), 2
        )
        joined = "\n".join(args)
        self.assertIn("--ignore-case", joined)
        self.assertIn("--sync", joined)
        self.assertIn("--bind=start:pos(3)", joined)
        for key in ("right", "left", "enter", "ctrl-o", "ctrl-s", "ctrl-r", "esc"):
            self.assertIn("--bind={0}:transform(".format(key), joined)


if __name__ == "__main__":
    unittest.main()
