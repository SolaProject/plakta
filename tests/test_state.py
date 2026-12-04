import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import plakta as state
from plakta import default_expanded, parse_markdown, parse_markdown_documents

SAMPLE = """## A

### One

- 条目一：`echo one` <!-- cmd -->

## B

### Two

- 条目二：`echo two` <!-- cmd -->
"""


class StateTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "state.json"

    def test_load_missing_is_fully_collapsed(self):
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, self.root.children[0].id)
        self.assertEqual(saved.expanded, set())
        self.assertEqual(saved.pane, "left")
        self.assertIsNone(saved.command)
        self.assertEqual(saved.scroll, 0)
        self.assertEqual(saved.left_offset, 0)

    def test_load_missing_expands_document_wrappers(self):
        root = parse_markdown_documents(
            [("doc", "# Doc\n\n## Cat\n\n- x\n")]
        )
        saved = state.load_state(self.path, root, "hash")
        self.assertIn(root.children[0].id, saved.expanded)
        self.assertEqual(saved.cursor, root.children[0].id)

    def test_save_and_restore_two_pane_state(self):
        category = self.root.children[1]
        section = category.children[0]
        entry = section.children[0]
        state.save_state(
            self.path,
            self.root,
            {category.id},
            section.id,
            "hash",
            pane="right",
            command=entry.id,
            scroll=5,
            left_offset=2,
        )
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, section.id)
        self.assertIn(category.id, saved.expanded)
        self.assertEqual(saved.pane, "right")
        self.assertEqual(saved.command, entry.id)
        self.assertEqual(saved.scroll, 5)
        self.assertEqual(saved.left_offset, 2)

    def test_changed_document_hash_uses_default_expansion(self):
        first = parse_markdown_documents(
            [("a.md", "# A\n\n## One\n\n- x\n")]
        )
        second = parse_markdown_documents(
            [("b.md", "# B\n\n## Two\n\n- y\n")]
        )
        state.save_state(
            self.path,
            first,
            set(),
            first.children[0].id,
            "hash-a",
        )
        saved = state.load_state(self.path, second, "hash-b")
        self.assertEqual(saved.expanded, default_expanded(second))
        self.assertIn(second.children[0].id, saved.expanded)
        self.assertEqual(saved.cursor, second.children[0].id)

    def test_corrupt_file_falls_back_to_collapsed_root(self):
        self.path.write_text("{not json", encoding="utf-8")
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, self.root.children[0].id)
        self.assertEqual(saved.expanded, set())
        self.assertEqual(saved.pane, "left")

    def test_stale_ids_are_dropped(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "md_hash": "hash",
                    "cursor": "sec-doesnotexist",
                    "expanded": ["sec-doesnotexist"],
                    "pane": "sideways",
                    "command": "nope",
                    "scroll": -3,
                    "left_offset": -1,
                }
            ),
            encoding="utf-8",
        )
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, self.root.children[0].id)
        self.assertNotIn("sec-doesnotexist", saved.expanded)
        self.assertEqual(saved.pane, "left")
        self.assertIsNone(saved.command)
        self.assertEqual(saved.scroll, 0)
        self.assertEqual(saved.left_offset, 0)

    def test_group_cursor_falls_back_to_first_heading(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "md_hash": "hash",
                    "cursor": "en-doesnotexist",
                    "expanded": [],
                }
            ),
            encoding="utf-8",
        )
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, self.root.children[0].id)

    def test_old_version_is_ignored(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": 2,
                    "expanded": [self.root.children[0].id],
                    "cursor": self.root.children[0].id,
                    "focus": self.root.id,
                }
            ),
            encoding="utf-8",
        )
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.expanded, set())
        self.assertEqual(saved.cursor, self.root.children[0].id)

    def test_restored_cursor_reveals_ancestors(self):
        entry = self.root.children[1].children[0].children[0]
        section = entry.parent
        category = section.parent
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "md_hash": "hash",
                    "cursor": section.id,
                    "expanded": [],
                    "command": entry.id,
                }
            ),
            encoding="utf-8",
        )
        saved = state.load_state(self.path, self.root, "hash")
        self.assertEqual(saved.cursor, section.id)
        self.assertIn(category.id, saved.expanded)
        self.assertEqual(saved.command, entry.id)

    def test_state_paths_are_per_pid(self):
        self.assertNotEqual(state.state_path("100"), state.state_path("200"))

    def test_state_and_parse_cache_use_plakta_subdirectories(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name}):
            base = Path(self.tmp.name) / "plakta"
            self.assertEqual(
                state.state_path("123"),
                base / "sessions" / "state-123.json",
            )
            self.assertEqual(state.parsed_cache_dir(), base / "parsed")
            self.assertEqual(
                state._tree_cache_path("hash"),
                base / "parsed" / "tree-v6-hash.pickle",
            )

    def test_reset_state(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name}):
            path = state.state_path("123")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}", encoding="utf-8")
            self.assertTrue(state.reset_state("123"))
            self.assertFalse(path.exists())
            self.assertFalse(state.reset_state("123"))


class PruneStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _make(self, name, content="{}"):
        path = self.dir / name
        path.write_text(content, encoding="utf-8")
        return path

    def test_prune_removes_state_of_dead_shell_only(self):
        dead = self._make("state-11111.json")
        alive = self._make("state-22222.json")
        default = self._make("state-default.json")
        unrelated = self._make("tree-v6-abc.pickle")
        with patch.object(state, "_pid_alive", side_effect=lambda pid: pid == 22222):
            removed = state.prune_states("99999", cache=self.dir)
        self.assertEqual(removed, 1)
        self.assertFalse(dead.exists())
        self.assertTrue(alive.exists())
        self.assertTrue(default.exists())
        self.assertTrue(unrelated.exists())

    def test_prune_never_removes_current_session(self):
        current = self._make("state-33333.json")
        with patch.object(state, "_pid_alive", return_value=False):
            removed = state.prune_states("33333", cache=self.dir)
        self.assertEqual(removed, 0)
        self.assertTrue(current.exists())

    def test_prune_ignores_non_pid_state_names(self):
        for name in ("state-default.json", "state-abc.json", "state-.json"):
            self._make(name)
        with patch.object(state, "_pid_alive", return_value=False):
            removed = state.prune_states("1", cache=self.dir)
        self.assertEqual(removed, 0)

    def test_prune_missing_cache_directory_is_harmless(self):
        self.assertEqual(
            state.prune_states("1", cache=self.dir / "missing"), 0
        )

    def test_pid_alive_recognizes_current_process(self):
        self.assertTrue(state._pid_alive(os.getpid()))

    def test_pid_alive_rejects_non_positive(self):
        self.assertFalse(state._pid_alive(0))
        self.assertFalse(state._pid_alive(-1))


if __name__ == "__main__":
    unittest.main()
