import unittest

import plakta as search
from plakta import parse_markdown

SAMPLE = """## 服务器维护

### Docker

**运行维护**

- 查看运行中容器：`docker ps` <!-- cmd -->
- 说明：只有正文才有的关键词

### Nginx

**配置**

```conf
history-limit 10000
```
"""


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)

    def test_fuzzy_is_case_insensitive(self):
        self.assertIsNotNone(search.fuzzy_score("docker", "Docker PS"))
        self.assertIsNotNone(search.fuzzy_score("DOCKER", "docker ps"))

    def test_fuzzy_subsequence(self):
        self.assertIsNotNone(search.fuzzy_score("dps", "docker ps"))
        self.assertIsNone(search.fuzzy_score("xyz", "docker ps"))

    def test_empty_query_returns_every_node(self):
        results = search.search_nodes(self.root, "")
        self.assertEqual(len(results), len(list(self.root.walk())) - 1)

    def test_command_search_matches_entry(self):
        results = search.search_nodes(self.root, "docker")
        titles = [node.title for node, _bc in results]
        self.assertTrue(any("docker ps" in title for title in titles))
        self.assertNotIn("服务器维护", titles)

    def test_body_search_matches_fenced_owner(self):
        results = search.search_nodes(self.root, "history-limit")
        titles = [node.title for node, _bc in results]
        self.assertEqual(titles, ["配置"])

    def test_body_only_text_is_searchable(self):
        results = search.search_nodes(self.root, "只有正文")
        titles = [node.title for node, _bc in results]
        self.assertTrue(any(t.startswith("说明") for t in titles))

    def test_results_retain_breadcrumb_context(self):
        results = search.search_nodes(self.root, "docker")
        node, breadcrumb = results[0]
        self.assertIn("服务器维护", breadcrumb)
        self.assertIn(node.title, breadcrumb)

    def test_heading_search_returns_only_headings(self):
        results = search.search_headings(self.root, "docker")
        self.assertTrue(results)
        self.assertTrue(
            all(node.kind in ("category", "section") for node, _path in results)
        )
        titles = [node.title for node, _path in results]
        self.assertIn("Docker", titles)
        self.assertNotIn("查看运行中容器", titles)

    def test_heading_search_returns_full_paths(self):
        results = search.search_headings(self.root, "docker")
        paths = [path for _node, path in results]
        self.assertIn("服务器维护 / Docker", paths)

    def test_heading_search_ignores_body_only_text(self):
        results = search.search_headings(self.root, "只有正文")
        self.assertEqual(results, [])

    def test_heading_search_empty_query(self):
        self.assertEqual(search.search_headings(self.root, ""), [])


if __name__ == "__main__":
    unittest.main()
