import unittest

from plakta import build_content_lines, parse_markdown, text_cells

SAMPLE = """## 服务器维护

### Docker

**运行维护**

- 查看运行中容器：`docker ps` <!-- cmd -->
- 配置目录：`/etc/nginx`

普通说明文字。

```conf
# ~/.tmux.conf
set -g mouse on
```

- 删除容器：`docker rm <container>` <!-- cmd -->
"""


GFM = """## GFM

### Elements

- **粗体** *斜体* ~~删除~~ `代码` [链接](https://example.com)
- ![替代文字](https://example.com/image.png)

> 引用文字

1. 第一步
2. 第二步
   1. 子步骤

- [x] 已完成
- [ ] 未完成

| 名称 | 说明 |
|---|---|
| A | 第一项 |
| B | 第二项 |

---

```python
print("hello")
```
"""


class ContentRenderTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(SAMPLE)
        self.category = self.root.children[0]
        self.section = self.category.children[0]
        self.lines = build_content_lines(self.category, 60)

    def _text(self, line):
        return "".join(span.text for span in line.spans)

    def test_keeps_structure_and_code_blocks(self):
        kinds = {line.kind for line in self.lines}
        self.assertIn("heading", kinds)
        self.assertIn("group", kinds)
        self.assertIn("item", kinds)
        self.assertIn("text", kinds)
        self.assertIn("code", kinds)
        rendered = "\n".join(self._text(line) for line in self.lines)
        self.assertIn("set -g mouse on", rendered)
        self.assertIn("普通说明文字", rendered)

    def test_command_ids_only_for_marked_entries(self):
        commands = []
        for line in self.lines:
            if line.command_id and line.command_id not in commands:
                commands.append(line.command_id)
        entries = [
            node
            for node in self.category.walk()
            if node.kind == "entry" and node.command
        ]
        self.assertEqual(commands, [node.id for node in entries])
        self.assertEqual(len(commands), 2)
        self.assertNotIn("<!--", "\n".join(self._text(line) for line in self.lines))

    def test_non_command_entry_has_no_command_id(self):
        info_lines = [
            line
            for line in self.lines
            if "配置目录" in self._text(line)
        ]
        self.assertTrue(info_lines)
        self.assertTrue(all(line.command_id is None for line in info_lines))

    def test_wrapped_continuation_keeps_command_id(self):
        narrow = build_content_lines(self.category, 18)
        command_lines = [line for line in narrow if line.command_id]
        self.assertGreater(len(command_lines), 2)
        first = command_lines[0].command_id
        self.assertTrue(
            len({line.command_id for line in command_lines}) >= 1
        )
        self.assertIn(first, {line.command_id for line in command_lines})

    def test_lines_fit_requested_width(self):
        for width in (12, 24, 40):
            for line in build_content_lines(self.category, width):
                self.assertLessEqual(text_cells(self._text(line)), width)

    def test_section_view_does_not_repeat_own_heading(self):
        lines = build_content_lines(self.section, 60)
        rendered = "\n".join(self._text(line) for line in lines)
        self.assertNotIn("▎ Docker", rendered)
        self.assertIn("运行维护", rendered)

    def test_inline_code_is_styled(self):
        styles = {
            span.style
            for line in self.lines
            for span in line.spans
        }
        self.assertIn("inline", styles)
        self.assertIn("command", styles)

    def test_inline_code_has_no_backticks(self):
        rendered = "\n".join(self._text(line) for line in self.lines)
        self.assertIn("docker ps", rendered)
        self.assertIn("/etc/nginx", rendered)
        self.assertNotIn("`", rendered)

    def test_only_output_command_span_is_accented(self):
        root = parse_markdown(
            "## A\n\n"
            "- 查看 `nginx` 状态：`systemctl status nginx` <!-- cmd -->\n"
        )
        lines = build_content_lines(root.children[0], 80)
        spans = [span for line in lines for span in line.spans]
        self.assertIn(
            "nginx",
            [span.text.strip() for span in spans if span.style == "inline"],
        )
        command_spans = [
            span for span in spans if span.style == "command_inline"
        ]
        self.assertIn(
            "systemctl status nginx",
            [span.text.strip() for span in command_spans],
        )
        self.assertNotIn(
            "nginx", [span.text.strip() for span in command_spans]
        )

    def test_marker_highlights_only_last_code_before_it(self):
        root = parse_markdown(
            "## A\n\n"
            "- 使用 `docker exec` 进入 `nginx`。<!-- cmd --> 后缀 `other`\n"
        )
        lines = build_content_lines(root.children[0], 80)
        spans = [span for line in lines for span in line.spans]
        commands = [
            span.text for span in spans if span.style == "command_inline"
        ]
        inline = [
            span.text for span in spans if span.style == "inline"
        ]
        self.assertEqual(commands, ["nginx"])
        self.assertIn("docker exec", inline)
        self.assertIn("other", inline)

    def test_marker_without_preceding_code_renders_no_command(self):
        with self.assertWarnsRegex(UserWarning, "no preceding inline code"):
            root = parse_markdown(
                "## A\n\n- 标记在代码前 <!-- cmd --> `nginx`\n"
            )
        lines = build_content_lines(root.children[0], 80)
        self.assertFalse(any(line.command_id for line in lines))
        self.assertFalse(
            any(
                span.style == "command_inline"
                for line in lines
                for span in line.spans
            )
        )

    def test_command_fence_is_one_selectable_block(self):
        root = parse_markdown(
            "## A\n\n"
            "```bash:cmd\n"
            "docker exec -it nginx /bin/bash\n"
            "  echo \"$(date)\"\n"
            "```\n\n"
            "```bash\n"
            "echo plain\n"
            "```\n"
        )
        lines = build_content_lines(root.children[0], 80)
        command_lines = [line for line in lines if line.command_id]
        self.assertTrue(command_lines)
        self.assertEqual(
            {line.command_id for line in command_lines},
            {command_lines[0].command_id},
        )
        rendered = "\n".join(
            "".join(span.text for span in line.spans) for line in lines
        )
        self.assertIn("docker exec -it nginx /bin/bash", rendered)
        self.assertIn('  echo "$(date)"', rendered)
        self.assertIn("echo plain", rendered)
        plain_lines = [
            line for line in lines if "echo plain" in "".join(
                span.text for span in line.spans
            )
        ]
        self.assertTrue(plain_lines)
        self.assertTrue(all(line.command_id is None for line in plain_lines))


class GfmRenderTests(unittest.TestCase):
    def setUp(self):
        self.root = parse_markdown(GFM)
        self.lines = build_content_lines(self.root.children[0], 70)
        self.rendered = "\n".join(
            "".join(span.text for span in line.spans) for line in self.lines
        )
        self.styles = {
            span.style for line in self.lines for span in line.spans
        }

    def test_inline_gfm_styles(self):
        for style in ("bold", "italic", "strike", "link", "inline"):
            self.assertIn(style, self.styles)
        self.assertIn("[Image] 替代文字", self.rendered)

    def test_nested_ordered_and_task_lists(self):
        self.assertIn("1. 第一步", self.rendered)
        self.assertIn("  1. 子步骤", self.rendered)
        self.assertIn("☑ 已完成", self.rendered)
        self.assertIn("☐ 未完成", self.rendered)

    def test_table_is_rendered_as_grid(self):
        table_lines = [line for line in self.lines if line.kind == "table"]
        self.assertGreaterEqual(len(table_lines), 3)
        text = "\n".join(
            "".join(span.text for span in line.spans) for line in table_lines
        )
        self.assertIn("名称", text)
        self.assertIn("│", text)
        self.assertIn("┼", text)
        self.assertIn("第一项", text)

    def test_code_block_and_rule(self):
        self.assertIn('│ print("hello")', self.rendered)
        code_lines = [line for line in self.lines if line.kind == "code"]
        self.assertTrue(code_lines)
        self.assertTrue(any(line.kind == "rule" for line in self.lines))

    def test_all_lines_fit_width(self):
        for width in (12, 24, 40, 70):
            for line in build_content_lines(self.root.children[0], width):
                text = "".join(span.text for span in line.spans)
                self.assertLessEqual(text_cells(text), width)


if __name__ == "__main__":
    unittest.main()
