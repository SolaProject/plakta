import unittest

from plakta import (
    collapse,
    default_expanded,
    expand,
    expand_heading_path,
    find_node,
    first_selectable,
    focus_parent,
    heading_ancestor,
    heading_parent,
    is_descendant,
    parent_target,
    resolve_focus,
    reveal,
    visible_index,
    visible_nav_nodes,
    visible_nodes,
)
from plakta import parse_markdown, parse_markdown_documents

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
        self.category = self.root.children[0]
        self.docker = self.category.children[0]
        self.group = self.docker.children[0]
        self.entry = self.group.children[0]

    def test_initial_view_shows_only_top_level_categories(self):
        visible = [
            n.title for n, _ in visible_nodes(self.root, default_expanded(self.root))
        ]
        self.assertEqual(visible, ["服务器维护", "终端操作"])
        self.assertEqual(default_expanded(self.root), set())

    def test_enter_focus_shows_only_direct_children(self):
        focus = resolve_focus(self.root, self.category.id)
        visible = [n.title for n, _ in visible_nodes(self.root, set(), focus)]
        self.assertEqual(visible, ["Docker"])
        self.assertEqual(first_selectable(self.root, focus).title, "Docker")

    def test_right_expands_inside_focused_view(self):
        focus = resolve_focus(self.root, self.category.id)
        expanded = set()
        expand(self.docker, expanded)
        visible = [n.title for n, _ in visible_nodes(self.root, expanded, focus)]
        self.assertEqual(visible, ["Docker", "运行维护", "查看容器：docker ps"])

    def test_group_is_always_expanded(self):
        focus = resolve_focus(self.root, self.docker.id)
        visible = [n.id for n, _ in visible_nodes(self.root, set(), focus)]
        self.assertIn(self.group.id, visible)
        self.assertIn(self.entry.id, visible)

    def test_focus_parent_walks_back_to_root(self):
        self.assertIs(focus_parent(self.docker, self.root), self.category)
        self.assertIs(focus_parent(self.category, self.root), self.root)
        self.assertIs(focus_parent(self.root, self.root), self.root)
        self.assertTrue(is_descendant(self.entry, self.category))
        self.assertFalse(is_descendant(self.category, self.entry))

    def test_reveal_expands_ancestors(self):
        expanded = set()
        reveal(self.entry, expanded)
        titles = [n.title for n, _ in visible_nodes(self.root, expanded)]
        self.assertIn(self.entry.title, titles)
        self.assertIn(self.group.id, expanded)

    def test_collapse_and_parent_target(self):
        expanded = set()
        expand(self.docker, expanded)
        self.assertTrue(collapse(self.docker, expanded))
        self.assertFalse(collapse(self.docker, expanded))
        self.assertEqual(parent_target(self.entry), self.group)
        self.assertEqual(parent_target(self.docker), self.category)
        self.assertIsNone(parent_target(self.category))

    def test_visible_index_and_find_node(self):
        visible = visible_nodes(self.root, set())
        self.assertEqual(visible_index(visible, self.root.children[1]), 1)
        self.assertIs(find_node(self.root, self.entry.id), self.entry)
        self.assertIs(first_selectable(self.root), self.root.children[0])

    def test_visible_nav_nodes_only_shows_headings(self):
        visible = visible_nav_nodes(self.root, set())
        self.assertEqual(
            [node.title for node, _depth in visible],
            ["服务器维护", "终端操作"],
        )
        visible = visible_nav_nodes(self.root, {self.category.id})
        self.assertEqual(
            [node.title for node, _depth in visible],
            ["服务器维护", "Docker", "终端操作"],
        )
        self.assertNotIn(self.entry.title, [node.title for node, _d in visible])

    def test_heading_parent_and_ancestor(self):
        self.assertIs(heading_parent(self.docker), self.category)
        self.assertIsNone(heading_parent(self.category))
        self.assertIs(heading_ancestor(self.group), self.docker)
        self.assertIs(heading_ancestor(self.entry), self.docker)

    def test_expand_heading_path_reveals_parent_category(self):
        expanded = set()
        expand_heading_path(self.docker, expanded)
        self.assertIn(self.category.id, expanded)

    def test_default_expanded_opens_document_wrappers_only(self):
        root = parse_markdown_documents(
            [
                ("a.md", "# Doc A\n\n## Cat\n\n### Sec\n\n- x\n"),
                ("b", "## Cat B\n\n- y\n"),
            ]
        )
        expanded = default_expanded(root)
        self.assertEqual({node.id for node in root.children}, expanded)
        self.assertNotIn(root.children[0].children[0].id, expanded)

        visible = visible_nav_nodes(root, expanded)
        self.assertEqual(
            [node.title for node, _depth in visible],
            ["Doc A", "Cat", "b", "Cat B"],
        )


if __name__ == "__main__":
    unittest.main()
