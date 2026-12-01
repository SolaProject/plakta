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

    def test_line_has_id_display_and_hidden_text(self):
        _node, line = self.entries[-1]
        fields = line.split("\t")
        self.assertEqual(len(fields), 3)
        self.assertIn("分类", fields[1])
        self.assertIn("只有正文才有的关键词", fields[2])
        self.assertNotIn("<!--", fields[2])

    def test_hidden_text_has_no_newlines_or_tabs(self):
        for _node, line in self.entries:
            fields = line.split("\t")
            self.assertEqual(len(fields), 3)
            self.assertNotIn("\n", fields[2])
            self.assertNotIn("\t", fields[2])
            self.assertNotIn("<!--", fields[2])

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
