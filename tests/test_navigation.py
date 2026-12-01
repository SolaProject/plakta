import unittest

from server_help.navigation import (
    collapse,
    default_expanded,
    expand,
    find_node,
    first_selectable,
    parent_target,
    reveal,
    visible_index,
    visible_nodes,
)
from server_help.parser import parse_markdown

SAMPLE = """## 服务器维护

### Docker

**运行维护**

- 查看容器：`docker ps` <!-- cmd -->

## 终端操作

- 前往行首：Ctrl+a
"""


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.docker = self.root.children[0].children[0]
        self.group = self.docker.children[0]
        self.entry = self.group.children[0]

    def test_default_expands_only_categories(self):
        visible = [n.title for n, _ in visible_nodes(self.root, default_expanded(self.root))]
        self.assertEqual(
            visible, ["服务器维护", "Docker", "终端操作", "前往行首：Ctrl+a"]
        )

    def test_expanding_section_shows_group_and_entries(self):
        expanded = default_expanded(self.root)
        expand(self.docker, expanded)
        visible = [n.title for n, _ in visible_nodes(self.root, expanded)]
        self.assertIn("运行维护", visible)
        self.assertIn("查看容器：docker ps", visible)

    def test_group_is_always_expanded(self):
        expanded = default_expanded(self.root)
        expand(self.docker, expanded)
        self.assertIn(self.group.id, [n.id for n, _ in visible_nodes(self.root, expanded)])
        self.assertNotIn(self.group.id, expanded)

    def test_reveal_expands_ancestors(self):
        expanded = set()
        reveal(self.entry, expanded)
        titles = [n.title for n, _ in visible_nodes(self.root, expanded)]
        self.assertIn(self.entry.title, titles)
        self.assertIn(self.group.id, expanded)

    def test_collapse_and_parent_target(self):
        expanded = default_expanded(self.root)
        expand(self.docker, expanded)
        self.assertTrue(collapse(self.docker, expanded))
        self.assertFalse(collapse(self.docker, expanded))
        self.assertEqual(parent_target(self.entry), self.group)
        self.assertEqual(parent_target(self.docker), self.root.children[0])
        self.assertIsNone(parent_target(self.root.children[0]))

    def test_visible_index_and_find_node(self):
        expanded = default_expanded(self.root)
        visible = visible_nodes(self.root, expanded)
        self.assertEqual(visible_index(visible, self.root.children[1]), 2)
        self.assertIs(find_node(self.root, self.entry.id), self.entry)
        self.assertIs(first_selectable(self.root), self.root.children[0])


if __name__ == "__main__":
    unittest.main()
