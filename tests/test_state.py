import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import help as state
from help import parse_markdown, parse_markdown_documents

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
