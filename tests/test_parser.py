import unittest

from plakta import parse_markdown


SAMPLE = """# 标题

## 服务器维护

### Docker

**运行维护**

- 查看运行中容器：`docker ps` <!-- cmd -->
- 查看路径：`/var/log/nginx`
- 查看 `nginx` 状态：`systemctl status nginx` <!-- cmd -->

**系统清理**

- 清理：`docker system prune` <!-- cmd -->

### Nginx

**配置**

```conf
worker_processes auto;
```

## 终端操作

- 搜索历史：Ctrl+r
- 前往行尾：Ctrl+e
"""


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)

    def test_headings_build_category_and_section(self):
        categories = [n.title for n in self.root.children]
        self.assertEqual(categories, ["服务器维护", "终端操作"])
        sections = [n.title for n in self.root.children[0].children]
        self.assertEqual(sections, ["Docker", "Nginx"])

    def test_groups_and_entries(self):
        docker = self.root.children[0].children[0]
        self.assertEqual([n.kind for n in docker.children], ["group", "group"])
        self.assertEqual(docker.children[0].title, "运行维护")
        self.assertEqual(len(docker.children[0].children), 3)

    def test_optional_group_level(self):
        terminal = self.root.children[1]
        self.assertEqual([n.kind for n in terminal.children], ["entry", "entry"])

    def test_marked_entry_extracts_command(self):
        entries = self.root.children[0].children[0].children[0].children
        self.assertEqual(entries[0].command, "docker ps")
        self.assertIsNone(entries[1].command)  # path is not a command

    def test_command_is_last_inline_code(self):
        entries = self.root.children[0].children[0].children[0].children
        self.assertEqual(entries[2].command, "systemctl status nginx")

    def test_marker_applies_to_last_code_before_it(self):
        root = parse_markdown(
            "## A\n\n"
            "- 使用 `docker exec` 进入容器，例如 `nginx`。<!-- cmd -->\n"
        )
        entry = root.children[0].children[0]
        self.assertEqual(entry.command, "nginx")

    def test_code_after_marker_is_not_a_command(self):
        root = parse_markdown(
            "## A\n\n- 执行 `first` <!-- cmd --> 然后 `second`\n"
        )
        entry = root.children[0].children[0]
        self.assertEqual(entry.command, "first")

    def test_unmarked_inline_code_is_not_a_command(self):
        root = parse_markdown("## A\n\n- 查看 `nginx` 状态：`systemctl status nginx`\n")
        entry = root.children[0].children[0]
        self.assertIsNone(entry.command)

    def test_marker_without_preceding_code_is_ignored(self):
        with self.assertWarnsRegex(UserWarning, "no preceding inline code"):
            root = parse_markdown(
                "## A\n\n- 标记在代码前 <!-- cmd --> `nginx`\n"
            )
        entry = root.children[0].children[0]
        self.assertIsNone(entry.command)

    def test_bash_cmd_fence_is_one_command_block(self):
        root = parse_markdown(
            "## A\n\n"
            "```bash:cmd\n"
            "docker exec -it nginx /bin/bash\n"
            "echo \"$(date)\"\n"
            "```\n"
        )
        entries = [
            node for node in root.walk() if node.kind == "entry"
        ]
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertTrue(entry.command_block)
        self.assertEqual(
            entry.command,
            'docker exec -it nginx /bin/bash\necho "$(date)"',
        )

    def test_ordinary_fences_are_not_commands(self):
        root = parse_markdown(
            "## A\n\n"
            "```bash\n"
            "echo plain\n"
            "```\n\n"
            "```python\n"
            "print('plain')\n"
            "```\n"
        )
        entries = [node for node in root.walk() if node.kind == "entry"]
        self.assertEqual(entries, [])

    def test_marker_is_not_used_for_fenced_blocks(self):
        root = parse_markdown(
            "## A\n\n"
            "```bash\n"
            "echo plain <!-- cmd -->\n"
            "```\n"
        )
        entries = [node for node in root.walk() if node.kind == "entry"]
        self.assertEqual(entries, [])

    def test_marker_is_not_in_display_title(self):
        entry = self.root.children[0].children[0].children[0].children[0]
        self.assertNotIn("<!--", entry.title)
        self.assertNotIn("cmd", entry.title)

    def test_section_content_includes_heading_and_list(self):
        docker = self.root.children[0].children[0]
        self.assertIn("### Docker", docker.content)
        self.assertIn("docker ps", docker.content)

    def test_fenced_block_is_preserved(self):
        nginx = self.root.children[0].children[1]
        self.assertIn("worker_processes auto;", nginx.content)

    def test_ids_are_unique_and_stable(self):
        ids = [n.id for n in self.root.walk() if n.kind != "root"]
        self.assertEqual(len(ids), len(set(ids)))
        again = parse_markdown(SAMPLE)
        again_ids = [n.id for n in again.walk() if n.kind != "root"]
        self.assertEqual(ids, again_ids)

    def test_duplicate_sibling_titles_get_distinct_ids(self):
        root = parse_markdown(
            "## A\n\n- 同名：`echo one` <!-- cmd -->\n- 同名：`echo one` <!-- cmd -->\n"
        )
        entries = root.children[0].children
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(entries[0].id, entries[1].id)


if __name__ == "__main__":
    unittest.main()
