import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from rich.console import Console

from server_help import cli
from server_help.parser import parse_markdown

SAMPLE = """## A

### One

- 可插入：`echo one` <!-- cmd -->
- 仅说明：`/etc/one`

## B

- 直接条目：Ctrl+a
"""


def line_for(node):
    return "{0}\t{1}".format(node.id, node.title)


class NavigationLoopTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.console = Console(file=io.StringIO())

    def test_pick_enters_section_and_returns_command(self):
        section = self.root.children[0].children[0]
        command_entry = section.children[0]

        responses = [
            ("", line_for(self.root.children[0])),  # enter category
            ("", line_for(section)),                # enter section
            ("", line_for(command_entry)),          # pick command
        ]

        def fake_fzf(*args, **kwargs):
            return responses.pop(0)

        with patch("server_help.cli._fzf", side_effect=fake_fzf):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=True
            )
        self.assertEqual(result, "echo one")

    def test_non_command_entry_does_not_return(self):
        category = self.root.children[0]
        section = category.children[0]
        plain_entry = section.children[1]

        calls = []
        responses = [
            ("", line_for(category)),
            ("", line_for(section)),
            ("", line_for(plain_entry)),
            (None, None),  # Esc
        ]

        def fake_fzf(*args, **kwargs):
            calls.append(kwargs.get("header", ""))
            return responses.pop(0)

        with patch("server_help.cli._fzf", side_effect=fake_fzf):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=True
            )
        self.assertIsNone(result)
        self.assertTrue(any("没有可插入命令" in header for header in calls))

    def test_browse_does_not_open_command_detail_page(self):
        category = self.root.children[0]
        section = category.children[0]
        command_entry = section.children[0]
        headers = []
        responses = [
            ("", line_for(category)),
            ("", line_for(section)),
            ("", line_for(command_entry)),
            ("esc", line_for(command_entry)),
        ]

        def fake_fzf(*args, **kwargs):
            if "header" in kwargs:
                headers.append(kwargs["header"])
            return responses.pop(0)

        with patch("server_help.cli._fzf", side_effect=fake_fzf):
            with patch("server_help.cli._render") as render:
                cli._run_navigation(
                    self.root, "hash", "test-pid", self.console, pick=False
                )
        render.assert_not_called()
        self.assertTrue(any("Ctrl+G" in header for header in headers))

    def test_browse_esc_returns_none(self):
        with patch("server_help.cli._fzf", return_value=(None, None)):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=False
            )
        self.assertIsNone(result)

    def test_enter_drills_into_category_and_starts_collapsed(self):
        category = self.root.children[0]
        section = category.children[0]
        responses = [
            ("", line_for(category)),
            ("esc", line_for(section)),
        ]

        with patch("server_help.cli._fzf", side_effect=lambda *a, **k: responses.pop(0)):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=True
            )
        self.assertIsNone(result)
        from server_help import state

        data = json.loads(state.state_path("test-pid").read_text(encoding="utf-8"))
        self.assertEqual(data["focus"], category.id)
        self.assertEqual(data["cursor"], section.id)
        self.assertEqual(data["expanded"], [])

    def test_left_with_zero_match_query_does_not_exit(self):
        category = self.root.children[0]
        responses = [
            ("left", None),
            ("esc", line_for(category)),
        ]
        with patch("server_help.cli._fzf", side_effect=lambda *a, **k: responses.pop(0)):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=False
            )
        self.assertIsNone(result)
        from server_help import state

        self.assertTrue(state.state_path("test-pid").exists())

    def test_enter_with_zero_match_is_ignored(self):
        category = self.root.children[0]
        responses = [
            ("", None),
            ("esc", line_for(category)),
        ]
        with patch("server_help.cli._fzf", side_effect=lambda *a, **k: responses.pop(0)):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=False
            )
        self.assertIsNone(result)

    def test_pick_config_group_does_not_open_page(self):
        root = parse_markdown(
            "## A\n\n### S\n\n**Config**\n\n```conf\nkey value\n```\n"
        )
        category = root.children[0]
        section = category.children[0]
        config = section.children[0]
        responses = [
            ("", line_for(category)),
            ("", line_for(section)),
            ("", line_for(config)),
            ("esc", line_for(config)),
        ]
        with patch("server_help.cli._fzf", side_effect=lambda *a, **k: responses.pop(0)):
            with patch("server_help.cli._render") as render:
                cli._run_navigation(
                    root, "hash", "test-pid", self.console, pick=True
                )
        render.assert_not_called()

    def test_esc_saves_highlighted_cursor(self):
        section = self.root.children[0].children[0]
        with patch("server_help.cli._fzf", return_value=("esc", line_for(section))):
            result = cli._run_navigation(
                self.root, "hash", "test-pid", self.console, pick=False
            )
        self.assertIsNone(result)
        from server_help import state

        data = json.loads(state.state_path("test-pid").read_text(encoding="utf-8"))
        self.assertEqual(data["cursor"], section.id)

    def test_search_locates_node(self):
        entry = self.root.children[1].children[0]
        with patch("server_help.cli._fzf", return_value=(None, line_for(entry))):
            found = cli._search(self.root, None)
        self.assertIs(found, entry)


class MainOutputTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_pick_writes_only_command_to_stdout(self):
        md = Path(__file__).resolve().parent.parent / "help.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("server_help.cli._fzf_version", return_value=None):
            with patch("server_help.cli._run_navigation", return_value="docker ps"):
                with redirect_stdout(out), redirect_stderr(err):
                    code = cli.main(["--pick", "--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "docker ps\n")
        self.assertEqual(err.getvalue(), "")

    def test_main_uses_single_process_for_new_fzf(self):
        md = Path(__file__).resolve().parent.parent / "help.md"
        out = io.StringIO()
        with patch("server_help.cli._fzf_version", return_value=(0, 75, 0)):
            with patch("server_help.cli._run_navigation_reload", return_value="x") as single:
                with patch("server_help.cli._run_navigation") as legacy:
                    with redirect_stdout(out):
                        code = cli.main(
                            ["--pick", "--md", str(md), "--shell-pid", "123"]
                        )
        self.assertEqual(code, 0)
        single.assert_called_once()
        legacy.assert_not_called()
        self.assertEqual(out.getvalue(), "x\n")

    def test_main_uses_legacy_for_old_fzf(self):
        md = Path(__file__).resolve().parent.parent / "help.md"
        out = io.StringIO()
        with patch("server_help.cli._fzf_version", return_value=(0, 44, 1)):
            with patch("server_help.cli._run_navigation_reload") as single:
                with patch("server_help.cli._run_navigation", return_value="y") as legacy:
                    with redirect_stdout(out):
                        code = cli.main(
                            ["--pick", "--md", str(md), "--shell-pid", "123"]
                        )
        self.assertEqual(code, 0)
        legacy.assert_called_once()
        single.assert_not_called()
        self.assertEqual(out.getvalue(), "y\n")

    def test_pick_without_selection_writes_nothing(self):
        md = Path(__file__).resolve().parent.parent / "help.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("server_help.cli._fzf_version", return_value=None):
            with patch("server_help.cli._run_navigation", return_value=None):
                with redirect_stdout(out), redirect_stderr(err):
                    code = cli.main(["--pick", "--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
