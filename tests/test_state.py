import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server_help import state
from server_help.parser import parse_markdown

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
        expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(cursor, self.root.children[0].id)
        self.assertEqual(expanded, set())
        self.assertIs(focus, self.root)

    def test_save_and_restore_focus_and_cursor(self):
        category = self.root.children[1]
        section = category.children[0]
        entry = section.children[0]
        expanded = {section.id}
        state.save_state(
            self.path, self.root, expanded, entry.id, "hash", focus=category
        )
        loaded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(cursor, entry.id)
        self.assertIs(focus, category)
        self.assertIn(section.id, loaded)

    def test_corrupt_file_falls_back_to_collapsed_root(self):
        self.path.write_text("{not json", encoding="utf-8")
        expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(cursor, self.root.children[0].id)
        self.assertEqual(expanded, set())
        self.assertIs(focus, self.root)

    def test_stale_ids_are_dropped(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "focus": "sec-doesnotexist",
                    "expanded": ["sec-doesnotexist"],
                    "cursor": "nope",
                }
            ),
            encoding="utf-8",
        )
        expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(cursor, self.root.children[0].id)
        self.assertNotIn("sec-doesnotexist", expanded)
        self.assertIs(focus, self.root)

    def test_old_version_is_ignored(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "expanded": [self.root.children[0].id],
                    "cursor": self.root.children[0].id,
                }
            ),
            encoding="utf-8",
        )
        expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(expanded, set())
        self.assertIs(focus, self.root)

    def test_restored_cursor_reveals_ancestors(self):
        entry = self.root.children[1].children[0].children[0]
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "focus": self.root.id,
                    "expanded": [],
                    "cursor": entry.id,
                }
            ),
            encoding="utf-8",
        )
        expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertEqual(cursor, entry.id)
        self.assertIs(focus, self.root)
        self.assertIn(self.root.children[1].id, expanded)

    def test_cursor_outside_focus_falls_back(self):
        self.path.write_text(
            json.dumps(
                {
                    "version": state.STATE_VERSION,
                    "focus": self.root.children[1].id,
                    "expanded": [],
                    "cursor": self.root.children[0].id,
                }
            ),
            encoding="utf-8",
        )
        _expanded, cursor, focus = state.load_state(self.path, self.root, "hash")
        self.assertIs(focus, self.root.children[1])
        self.assertEqual(cursor, self.root.children[1].children[0].id)

    def test_state_paths_are_per_pid(self):
        self.assertNotEqual(state.state_path("100"), state.state_path("200"))

    def test_reset_state(self):
        with patch.dict(os.environ, {"XDG_CACHE_HOME": self.tmp.name}):
            path = state.state_path("123")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}", encoding="utf-8")
            self.assertTrue(state.reset_state("123"))
            self.assertFalse(path.exists())
            self.assertFalse(state.reset_state("123"))


if __name__ == "__main__":
    unittest.main()
