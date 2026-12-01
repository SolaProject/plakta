import unittest

from server_help.parser import parse_markdown
from server_help.renderer import clean_markdown
from server_help.search import entry_index, search_entries

SAMPLE = """## 分类

### 分区

**分组**

- 查看容器：`docker ps` <!-- cmd -->
- 说明文字：只有正文才有的关键词 `abc`
"""


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.entries = search_entries(self.root)

    def test_every_node_has_a_search_line(self):
        self.assertEqual(len(self.entries), len(list(self.root.walk())) - 1)

    def test_line_has_id_and_searchable_display(self):
        _node, line = self.entries[-1]
        fields = line.split("\t")
        self.assertEqual(len(fields), 2)
        self.assertIn("分类", fields[1])
        self.assertIn("只有正文才有的关键词", fields[1])
        self.assertNotIn("<!--", fields[1])

    def test_search_display_has_no_newlines_or_tabs(self):
        for _node, line in self.entries:
            fields = line.split("\t")
            self.assertEqual(len(fields), 2)
            self.assertNotIn("\n", fields[1])
            self.assertNotIn("\t", fields[1])
            self.assertNotIn("<!--", fields[1])

    def test_ancestors_do_not_search_descendant_text(self):
        lines = {node.title: line for node, line in self.entries}
        self.assertNotIn("只有正文才有的关键词", lines["分类"])
        self.assertIn("只有正文才有的关键词", lines["说明文字：只有正文才有的关键词 abc"])

    def test_fenced_code_is_still_searchable_from_its_owner(self):
        root = parse_markdown(
            "## A\n\n### S\n\n**Config**\n\n```conf\nhistory-limit 10000\n```\n"
        )
        lines = {node.title: line for node, line in search_entries(root)}
        self.assertIn("history-limit", lines["Config"])
        self.assertNotIn("history-limit", lines["S"])
        self.assertNotIn("history-limit", lines["A"])

    def test_entry_index(self):
        node = self.root.children[0].children[0].children[0].children[1]
        index = entry_index(node, self.entries)
        self.assertIs(self.entries[index][0], node)

    def test_clean_markdown_removes_marker(self):
        text = "- x：`docker ps` <!-- cmd -->\n- y：`/etc/nginx`"
        cleaned = clean_markdown(text)
        self.assertNotIn("cmd", cleaned)
        self.assertIn("docker ps", cleaned)
        self.assertIn("/etc/nginx", cleaned)
        # The marker cleanup must not eat line breaks and merge list items.
        self.assertEqual(len(cleaned.splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
