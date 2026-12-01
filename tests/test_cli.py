import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from server_help import cli, state
from server_help.parser import parse_markdown

SAMPLE = """## A

### S

- 可插入：`echo one` <!-- cmd -->
"""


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
        with patch("server_help.tui.run", return_value="docker ps"):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["--pick", "--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "docker ps\n")
        self.assertEqual(err.getvalue(), "")

    def test_pick_without_selection_writes_nothing(self):
        md = Path(__file__).resolve().parent.parent / "help.md"
        out, err = io.StringIO(), io.StringIO()
        with patch("server_help.tui.run", return_value=None):
            with redirect_stdout(out), redirect_stderr(err):
                code = cli.main(["--pick", "--md", str(md), "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")

    def test_reset_deletes_session_state(self):
        path = state.state_path("123")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["--reset", "--shell-pid", "123"])
        self.assertEqual(code, 0)
        self.assertFalse(path.exists())
        self.assertIn("已重置", out.getvalue())


class TreeCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        self.root = parse_markdown(SAMPLE)

    def test_cache_round_trip_preserves_tree(self):
        cli._save_cached_tree("hash", self.root)
        loaded = cli._load_cached_tree("hash")
        self.assertIsNotNone(loaded)
        self.assertEqual(
            [n.id for n in loaded.walk()],
            [n.id for n in self.root.walk()],
        )
        entry = [n for n in loaded.walk() if n.command][0]
        self.assertEqual(entry.command, "echo one")
        self.assertEqual(entry.parent.kind, "section")

    def test_corrupt_cache_is_ignored(self):
        path = cli._tree_cache_path("hash")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not a pickle")
        self.assertIsNone(cli._load_cached_tree("hash"))

    def test_load_tree_parses_only_once(self):
        calls = []
        real_parse = parse_markdown

        def counting_parse(text):
            calls.append(text)
            return real_parse(text)

        text = SAMPLE
        with patch("server_help.cli.parse_markdown", side_effect=counting_parse):
            first = cli._load_tree(Path("help.md"), text, "hash")
            second = cli._load_tree(Path("help.md"), text, "hash")
        self.assertEqual(len(calls), 1)
        self.assertEqual([n.id for n in first.walk()], [n.id for n in second.walk()])


if __name__ == "__main__":
    unittest.main()
