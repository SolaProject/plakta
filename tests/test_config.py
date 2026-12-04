import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import plakta as app
from plakta import (
    AppConfig,
    KeyBindings,
    OutlineStyle,
    PreviewStyle,
    StyleConfig,
    Tui,
    build_content_lines,
    default_config,
    display_key_name,
    key_token,
    load_config,
    normalize_key_name,
    parse_markdown,
    resolve_curses_color,
    text_cells,
)


class ConfigLoadingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_missing_file_keeps_current_defaults(self):
        config = load_config(self.root / "missing.toml")
        self.assertIsNone(config.error)
        self.assertEqual(config.style.accent_color, "#d79921")
        self.assertEqual(config.style.default_bg, "default")
        self.assertEqual(config.style.selected_bg, "#303030")
        self.assertEqual(config.style.preview.bullet, "•")
        self.assertEqual(config.style.selection_marker, "▍")
        self.assertEqual(config.style.outline.ratio, 0.36)
        self.assertEqual(config.style.outline.min_width, 16)
        self.assertEqual(config.style.default_fg, "default")
        self.assertEqual(config.style.selected_fg, "default")
        self.assertEqual(config.style.outline.collapsed, "▶")
        self.assertEqual(config.style.outline.expanded, "▼")
        self.assertEqual(config.style.outline.leaf, "￭")
        self.assertEqual(config.style.preview.command, "$")
        self.assertEqual(config.style.preview.heading, "▎")
        self.assertEqual(config.style.preview.code_gutter, "│")
        self.assertEqual(config.style.preview.inline_code_fg, "#AAAAAA")
        self.assertTrue(config.style.preview.command_bold)
        self.assertEqual(config.style.search_marker, "▸")
        self.assertEqual(config.style.focus_marker, "●")
        self.assertEqual(config.keys.key("edit"), "e")
        self.assertEqual(config.language, "en")

    def test_language_is_loaded_and_normalized(self):
        path = self.root / "config.toml"
        path.write_text('language = "zh-CN"\n', encoding="utf-8")
        self.assertEqual(load_config(path).language, "zh-CN")

        path.write_text('language = "zh-Hans"\n', encoding="utf-8")
        self.assertEqual(load_config(path).language, "zh-CN")

        path.write_text('language = "en-US"\n', encoding="utf-8")
        self.assertEqual(load_config(path).language, "en")

        path.write_text('language = "klingon"\n', encoding="utf-8")
        self.assertEqual(load_config(path).language, "en")

    def test_style_and_keys_are_loaded(self):
        path = self.root / "config.toml"
        path.write_text(
            "\n".join(
                [
                    "[style]",
                    'accent_color = "#00ff00"',
                    'default_fg = "#eeeeee"',
                    'default_bg = "#101010"',
                    "selected_bg = 17",
                    'selected_fg = "#ffffff"',
                    'selection_marker = ">"',
                    'search_marker = "@"',
                    'focus_marker = "F"',
                    'unfocused_marker = "U"',
                    "[style.outline]",
                    'collapsed = "+"',
                    'expanded = "-"',
                    'leaf = "."',
                    "ratio = 0.5",
                    "min_width = 22",
                    "[style.preview]",
                    'bullet = "*"',
                    'command = "!"',
                    'heading = "#"',
                    'code_gutter = "|"',
                    'quote_gutter = ":"',
                    'rule = "~"',
                    'inline_code_fg = "#202020"',
                    "command_bold = false",
                    "[keys]",
                    'edit = "x"',
                    'search = "Ctrl+F"',
                    'up = "k"',
                ]
            ),
            encoding="utf-8",
        )
        config = load_config(path)
        self.assertIsNone(config.error)
        self.assertEqual(config.style.accent_color, "#00ff00")
        self.assertEqual(config.style.default_fg, "#eeeeee")
        self.assertEqual(config.style.default_bg, "#101010")
        self.assertEqual(config.style.selected_fg, "#ffffff")
        self.assertEqual(config.style.selected_bg, 17)
        self.assertEqual(config.style.preview.bullet, "*")
        self.assertEqual(config.style.selection_marker, ">")
        self.assertEqual(config.style.outline.collapsed, "+")
        self.assertEqual(config.style.outline.expanded, "-")
        self.assertEqual(config.style.outline.leaf, ".")
        self.assertEqual(config.style.preview.command, "!")
        self.assertEqual(config.style.preview.heading, "#")
        self.assertEqual(config.style.preview.code_gutter, "|")
        self.assertEqual(config.style.preview.quote_gutter, ":")
        self.assertEqual(config.style.search_marker, "@")
        self.assertEqual(config.style.focus_marker, "F")
        self.assertEqual(config.style.unfocused_marker, "U")
        self.assertEqual(config.style.preview.rule, "~")
        self.assertEqual(config.style.preview.inline_code_fg, "#202020")
        self.assertFalse(config.style.preview.command_bold)
        self.assertEqual(config.style.outline.ratio, 0.5)
        self.assertEqual(config.style.outline.min_width, 22)
        self.assertEqual(config.keys.key("edit"), "x")
        self.assertEqual(config.keys.key("search"), "ctrl+f")
        self.assertEqual(config.keys.key("up"), "k")

    def test_invalid_values_keep_defaults_and_bad_toml_reports_error(self):
        path = self.root / "config.toml"
        path.write_text(
            "[style]\n"
            'accent_color = "not-a-color"\n'
            "[style.outline]\n"
            "ratio = 5\n"
            "min_width = 1\n",
            encoding="utf-8",
        )
        config = load_config(path)
        self.assertEqual(config.style.accent_color, "#d79921")
        self.assertEqual(config.style.outline.ratio, 0.36)
        self.assertEqual(config.style.outline.min_width, 16)

        path.write_text("[style\n", encoding="utf-8")
        broken = load_config(path)
        self.assertIsNotNone(broken.error)

    def test_config_path_uses_xdg_config_home(self):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.root)}):
            self.assertEqual(
                app.config_path(), self.root / "plakta" / "config.toml"
            )

    def test_example_config_is_valid(self):
        path = Path(__file__).resolve().parent.parent / "config.example.toml"
        config = load_config(path)
        self.assertIsNone(config.error)
        self.assertEqual(config.style.accent_color, "#d79921")
        self.assertEqual(config.keys.key("edit"), "e")
        self.assertEqual(config.language, "en")

    def test_key_names_are_normalized(self):
        self.assertEqual(normalize_key_name("Escape"), "esc")
        self.assertEqual(normalize_key_name("^S"), "ctrl+s")
        self.assertEqual(normalize_key_name("C-S"), "ctrl+s")
        self.assertEqual(normalize_key_name("Page_Up"), "pageup")
        self.assertEqual(display_key_name("ctrl+s"), "Ctrl+S")
        self.assertEqual(display_key_name("pageup"), "PgUp")
        self.assertEqual(display_key_name("e"), "E")

    def test_key_tokens_match_curses_input(self):
        self.assertEqual(key_token("\t"), "tab")
        self.assertEqual(key_token("\n"), "enter")
        self.assertEqual(key_token("\x13"), "ctrl+s")
        self.assertEqual(key_token("\x1b"), "esc")
        self.assertEqual(key_token(9), "tab")


class ConfigRenderingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_path = Path(self.tmp.name) / "state.json"

    def test_hex_colors_map_to_xterm_palette(self):
        self.assertEqual(resolve_curses_color("#303030", 256), 236)
        self.assertEqual(resolve_curses_color("#d79921", 256), 172)
        self.assertEqual(resolve_curses_color("default", 256), -1)

    def test_custom_bullet_changes_content_marker(self):
        root = parse_markdown("## A\n\n- note: `x`\n")
        rendered = build_content_lines(root.children[0], 60, bullet="*")
        text = "\n".join(
            "".join(span.text for span in line.spans) for line in rendered
        )
        self.assertIn("* note", text)

    def test_custom_preview_markers(self):
        root = parse_markdown(
            "## A\n\n### S\n\n> quote\n\n```\ncode\n```\n\n---\n\n"
            "- note: `x`\n"
            "- cmd: `echo hi` <!-- cmd -->\n"
        )
        style = StyleConfig(
            preview=PreviewStyle(
                heading="#",
                command="!",
                code_gutter="|",
                quote_gutter=":",
                rule="~",
            )
        )
        rendered = build_content_lines(root.children[0], 60, style=style)
        text = "\n".join(
            "".join(span.text for span in line.spans) for line in rendered
        )
        self.assertIn("# S", text)
        self.assertIn(": quote", text)
        self.assertIn("| code", text)
        self.assertIn("~" * 10, text)
        self.assertIn("! cmd", text)
        self.assertIn("• note", text)

    def test_custom_outline_and_focus_markers(self):
        config = AppConfig(
            style=StyleConfig(
                outline=OutlineStyle(collapsed="+", expanded="-", leaf="."),
                focus_marker="F",
                unfocused_marker="U",
            )
        )
        root = parse_markdown("## A\n\n### S\n")
        tui = Tui(root, self.state_path, "hash", config=config)
        category = root.children[0]
        section = category.children[0]
        self.assertEqual(tui._nav_icon(category), "+")
        tui.expanded.add(category.id)
        self.assertEqual(tui._nav_icon(category), "-")
        self.assertEqual(tui._nav_icon(section), ".")
        drawn = []
        tui._safe = lambda y, x, text, attr=0, max_cells=None: drawn.append(text)
        layout = tui._layout()
        tui._draw_box(layout, layout.left_x, layout.left_w, "T", True)
        tui._draw_box(layout, layout.left_x, layout.left_w, "T", False)
        self.assertTrue(any("F T" in text for text in drawn))
        self.assertTrue(any("U T" in text for text in drawn))

    def test_custom_outline_width_and_minimum(self):
        config = AppConfig(
            style=StyleConfig(outline=OutlineStyle(ratio=0.5, min_width=20))
        )
        tui = Tui(parse_markdown("## A\n"), self.state_path, "hash", config=config)
        tui._screen_size = lambda: (30, 100)
        self.assertEqual(tui._layout().left_w, 50)
        tui._screen_size = lambda: (30, 40)
        self.assertEqual(tui._layout().left_w, 19)

    def test_custom_keys_drive_actions(self):
        keys = KeyBindings()
        keys.values.update({"edit": "x", "search": "ctrl+f"})
        config = AppConfig(keys=keys)
        tui = Tui(parse_markdown("## A\n"), self.state_path, "hash", config=config)
        with patch.object(tui, "_edit_current_document") as edit:
            tui.handle("x")
            edit.assert_called_once_with()
        with patch.object(tui, "_edit_current_document") as edit:
            tui.handle("e")
            edit.assert_not_called()
        with patch.object(tui, "_start_search") as search:
            tui.handle("\x06")  # Ctrl+F
            search.assert_called_once_with()

    def test_shortcut_hints_bold_keys_and_dim_notes(self):
        tui = Tui(parse_markdown("## A\n"), self.state_path, "hash")
        header = tui._header_hint_spans()
        bold = [span.text for span in header if span.style == "bold"]
        muted = [span.text for span in header if span.style == "muted"]
        self.assertIn("Tab", bold)
        self.assertIn("Ctrl+S", bold)
        self.assertIn("E", bold)
        self.assertTrue(any("Focus" in text for text in muted))

        footer = tui._hint_spans(
            "footer_commands",
            {"enter", "left", "toggle_pane", "up", "down", "page_up", "page_down"},
            {"position"},
            position="Command 1/2",
            enter="Enter",
            left="←",
            toggle_pane="Tab",
            up="↑",
            down="↓",
            page_up="PgUp",
            page_down="PgDn",
        )
        bold = [span.text for span in footer if span.style == "bold"]
        normal = [span.text for span in footer if span.style == "text"]
        self.assertIn("Enter", bold)
        self.assertIn("PgUp", bold)
        self.assertIn("Command 1/2", normal)

        search = tui._hint_spans(
            "search_hints",
            {"select", "jump", "cancel"},
            select="↑↓",
            jump="Enter",
            cancel="Esc",
        )
        bold = [span.text for span in search if span.style == "bold"]
        self.assertEqual(bold, ["↑↓", "Enter", "Esc"])

    def test_header_hints_collapse_by_priority_and_restore(self):
        tui = Tui(parse_markdown("## A\n"), self.state_path, "hash")

        wide = "".join(span.text for span in tui._header_hint_spans(200))
        self.assertIn("Esc Quit", wide)
        self.assertIn("Tab Focus", wide)
        self.assertIn("Ctrl+E Collapse all", wide)
        self.assertIn("Ctrl+T Mouse", wide)

        for width in (100, 80, 60, 50, 40, 30, 20, 10):
            text = "".join(
                span.text for span in tui._header_hint_spans(width)
            )
            self.assertLessEqual(text_cells(text), width)

        narrow = "".join(span.text for span in tui._header_hint_spans(20))
        self.assertIn("Esc Quit", narrow)
        self.assertIn("Tab Focus", narrow)
        self.assertNotIn("Collapse all", narrow)
        self.assertNotIn("Expand all", narrow)
        self.assertNotIn("Ctrl+R", narrow)

        # A hidden hint must not disable the actual key.
        with patch.object(tui, "_edit_current_document") as edit:
            tui.handle("e")
            edit.assert_called_once_with()

        restored = "".join(span.text for span in tui._header_hint_spans(200))
        self.assertEqual(restored, wide)

    def test_language_controls_ui_notices(self):
        root = parse_markdown("## A\n\n- note: `x`\n")
        english = Tui(root, self.state_path, "hash")
        chinese = Tui(
            root, self.state_path, "hash", config=AppConfig(language="zh-CN")
        )
        english._move_command(1)
        chinese._move_command(1)
        self.assertIn("no output", english.notice)
        self.assertIn("没有", chinese.notice)

    def test_custom_selection_marker_is_drawn(self):
        config = AppConfig(style=StyleConfig(selection_marker=">"))
        tui = Tui(parse_markdown("## A\n"), self.state_path, "hash", config=config)
        drawn = []
        tui._safe = lambda y, x, text, attr=0, max_cells=None: drawn.append(text)
        tui._fill = lambda *args, **kwargs: None
        tui._draw_pane_row(0, 0, 20, "row", True)
        self.assertIn(">", drawn)


if __name__ == "__main__":
    unittest.main()
