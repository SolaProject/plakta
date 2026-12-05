#!/usr/bin/env -S uv run --script
# Copyright (C) 2026 SolaProject
# SPDX-License-Identifier: GPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version. It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "markdown-it-py>=3.0",
# ]
# ///

from __future__ import annotations

import argparse
import ast
import curses
import hashlib
import json
import locale
import os
import pickle
import re
import shlex
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from markdown_it import MarkdownIt

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9/3.10 test runners
    tomllib = None

TOMLDecodeError = tomllib.TOMLDecodeError if tomllib is not None else ValueError


def _strip_toml_comment(line: str) -> str:
    quote = ""
    escaped = False
    output: List[str] = []
    for char in line:
        if escaped:
            output.append(char)
            escaped = False
            continue
        if char == "\\" and quote == '"':
            output.append(char)
            escaped = True
            continue
        if quote:
            output.append(char)
            if char == quote:
                quote = ""
            continue
        if char in ('"', "'"):
            quote = char
            output.append(char)
            continue
        if char == "#":
            break
        output.append(char)
    return "".join(output)


def _parse_toml_value(value: str):
    if value in ("true", "false"):
        return value == "true"
    if value[:1] in ('"', "'"):
        try:
            return ast.literal_eval(value)
        except (SyntaxError, ValueError) as exc:
            raise ValueError("invalid string: {0}".format(value)) from exc
    try:
        return int(value, 0)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError as exc:
        raise ValueError("invalid config value: {0}".format(value)) from exc


def _parse_toml(data: bytes) -> dict:
    """Parse TOML, with a small fallback for Python versions before tomllib."""
    text = data.decode("utf-8")
    if tomllib is not None:
        return tomllib.loads(text)
    result: dict = {}
    current = result
    for line_number, raw_line in enumerate(text.splitlines(), start=1):
        line = _strip_toml_comment(raw_line).strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            parts = [part.strip() for part in section.split(".")]
            if not section or any(not part for part in parts):
                raise ValueError("line {0}: invalid section".format(line_number))
            current = result
            for part in parts:
                current = current.setdefault(part, {})
                if not isinstance(current, dict):
                    raise ValueError("line {0}: duplicate section".format(line_number))
            continue
        if "=" not in line:
            raise ValueError("line {0}: missing =".format(line_number))
        key, value = line.split("=", 1)
        key = key.strip()
        if not key:
            raise ValueError("line {0}: missing key name".format(line_number))
        current[key] = _parse_toml_value(value.strip())
    return result


# ---------- Parser ----------
"""Parse Markdown into a navigable content tree.

The Markdown files are the single source of truth.  Navigation structure comes
from headings and list items, never from a separate menu/config file.

Command entries are marked with a trailing HTML comment:

    - 查看运行中容器：`docker ps` <!-- cmd -->

The comment is invisible in rendered Markdown.  It marks only the last inline
code span before the marker on the same line; earlier inline code stays ordinary
text.  Multi-line commands use a fenced block whose info string is `bash:cmd`.
"""


import hashlib
import re
import warnings
from dataclasses import dataclass, field
from typing import Iterable, List, Optional


CMD_MARKER_RE = re.compile(r"^<!--\s*cmd\s*-->$", re.IGNORECASE)
COMMAND_FENCE_INFO = "bash:cmd"


# ---------- Runtime configuration ----------

DEFAULT_KEYS = {
    "quit": "esc",
    "search": "ctrl+s",
    "edit": "e",
    "reset_outline": "ctrl+r",
    "expand_all": "ctrl+a",
    "collapse_all": "ctrl+e",
    "toggle_mouse": "ctrl+t",
    "toggle_pane": "tab",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "enter": "enter",
    "backspace": "backspace",
    "page_up": "pageup",
    "page_down": "pagedown",
    "home": "home",
    "end": "end",
    "clear_search": "ctrl+u",
}

_KEY_ALIASES = {
    "escape": "esc",
    "return": "enter",
    "bs": "backspace",
    "pgup": "pageup",
    "pgdn": "pagedown",
    "page_up": "pageup",
    "page_down": "pagedown",
    "spacebar": "space",
    "del": "delete",
}


def normalize_key_name(value) -> Optional[str]:
    """Normalize a configured key name for comparison with curses input."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    token = raw.lower()
    token = _KEY_ALIASES.get(token, token)
    if token.startswith("^") and len(token) == 2:
        token = "ctrl+" + token[1:]
    elif token.startswith("c-") and len(token) == 3:
        token = "ctrl+" + token[2:]
    elif token.startswith("control-") and len(token) == 9:
        token = "ctrl+" + token[8:]
    if token.startswith("ctrl+") and len(token) == 6:
        return token
    if token in {
        "esc",
        "tab",
        "enter",
        "backspace",
        "delete",
        "insert",
        "home",
        "end",
        "up",
        "down",
        "left",
        "right",
        "pageup",
        "pagedown",
        "space",
        "ctrl+space",
    }:
        return token
    if re.fullmatch(r"f(?:[1-9]|1[0-2])", token):
        return token
    if len(raw) == 1:
        return raw.lower()
    return token


@dataclass
class OutlineStyle:
    collapsed: str = "▶"
    expanded: str = "▼"
    leaf: str = "￭"
    ratio: float = 0.36
    min_width: int = 16


@dataclass
class PreviewStyle:
    bullet: str = "•"
    command: str = "$"
    heading: str = "▎"
    code_gutter: str = "│"
    quote_gutter: str = "│"
    rule: str = "─"
    inline_code_fg: object = "#AAAAAA"
    command_bold: bool = True


@dataclass
class StyleConfig:
    accent_color: object = "#d79921"
    default_fg: object = "default"
    default_bg: object = "default"
    selected_fg: object = "default"
    selected_bg: object = "#303030"
    selection_marker: str = "▍"
    search_marker: str = "▸"
    focus_marker: str = "●"
    unfocused_marker: str = "○"
    outline: OutlineStyle = field(default_factory=OutlineStyle)
    preview: PreviewStyle = field(default_factory=PreviewStyle)


@dataclass
class KeyBindings:
    values: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_KEYS))

    def key(self, action: str) -> str:
        return self.values.get(action, DEFAULT_KEYS.get(action, ""))


DEFAULT_LANGUAGE = "en"
PRODUCT_SIGNATURE = "plakta"
SUPPORTED_LANGUAGES = ("en", "zh-CN")

TRANSLATIONS = {
    "en": {
        "header_hint": (
            "{toggle_pane} Focus  {edit} Edit  {search} Search  "
            "{reset_outline} Reset outline  {expand_all} Expand all  "
            "{collapse_all} Collapse all  {toggle_mouse} Mouse  {quit} Quit"
        ),
        "terminal_too_small": "Terminal too small (minimum 40x7)",
        "outline": "Outline",
        "content": "Content",
        "outline_count": "Outline {index}/{total}",
        "content_empty": "(This section has no body content)",
        "footer_left": (
            "{position} · {enter} Preview · "
            "{left}/{right} Collapse/Expand · {toggle_pane} Right pane"
        ),
        "footer_commands": (
            "{position} · {enter} Output · "
            "{left}/{toggle_pane} Outline · {up}{down} Select · "
            "{page_up}/{page_down} Scroll"
        ),
        "footer_no_commands": (
            "No output commands in this section · {left}/{toggle_pane} Outline · "
            "{page_up}/{page_down} Scroll"
        ),
        "command_count": "Command {index}/{total}",
        "mouse_off_suffix": " · Mouse off",
        "search_outline_title": "Search outline {index}/{total}",
        "search_page_title": "Search page {index}/{total}",
        "search_scope_outline": "Search outline",
        "search_scope_page": "Search page",
        "search_empty": "Type a keyword to search",
        "search_no_match": "No matching results",
        "search_placeholder": "  Type a keyword",
        "search_hints": (
            "  {select} Select  {jump} Jump  {cancel} Cancel"
        ),
        "expanded": "Expanded: {title}",
        "collapsed": "Collapsed: {title}",
        "returned": "Returned to: {title}",
        "at_root": "Already at root",
        "expanded_all": "Expanded all headings",
        "collapsed_all": "Collapsed all headings",
        "reset_outline": "Outline reset",
        "no_commands_scroll": (
            "This section has no output commands; scroll to read"
        ),
        "no_commands": "This section has no output commands",
        "no_commands_now": "No output commands available",
        "no_document": "Current content has no associated Markdown file",
        "no_reload": "This session has no document reload configured",
        "editor_failed": "Could not start editor {editor}: {error}",
        "reload_failed": "Reload after editing failed: {error}",
        "editor_exit_reload": (
            "Editor exited with status {status}; reloaded: {path}"
        ),
        "reloaded": "Reloaded: {path}",
        "line_location": "Line {line} · {location}",
        "line_only": "Line {line}",
        "located": "Located: {target}",
        "focus_left": "Focus: left outline",
        "focus_right": "Focus: right content",
        "mouse_enabled": "Mouse enabled",
        "mouse_disabled": (
            "Mouse disabled; terminal-native selection/copy is available"
        ),
        "image_placeholder": "[Image] {alt}",
        "image_no_description": "no description",
        "column_label": "Column {column}",
        "read_error": "Could not read help file {path}: {error}",
        "reload_read_error": "Could not re-read help files",
        "parse_error": "Could not parse help files: {error}",
        "no_headings": "Help files contain no navigable headings: {paths}",
        "reset_state_done": "Reset browse state: {path}",
        "reset_state_missing": "No browse state found: {path}",
        "cli_description": "Plakta: interactive terminal help browser (curses, two panes)",
        "cli_reset_help": "Delete the saved browse state for this shell session",
        "cli_shell_pid_help": (
            "PID of the current interactive shell (defaults to the parent PID)"
        ),
        "cli_md_help": "Help Markdown path (overrides automatic discovery)",
        "config_read_error": "Could not read configuration file {path}: {error}",
        "config_invalid": "Invalid configuration file: {path}",
    },
    "zh-CN": {
        "header_hint": (
            "{toggle_pane} 焦点  {edit} 编辑  {search} 搜索  "
            "{reset_outline} 重置大纲  {expand_all} 展开全部  "
            "{collapse_all} 折叠全部  {toggle_mouse} 鼠标  {quit} 退出"
        ),
        "terminal_too_small": "终端太小（至少 40×7）",
        "outline": "大纲",
        "content": "内容",
        "outline_count": "大纲 {index}/{total}",
        "content_empty": "（此分类没有正文内容）",
        "footer_left": (
            "{position} · {enter} 预览 · "
            "{left}/{right} 折叠/展开 · {toggle_pane} 右侧"
        ),
        "footer_commands": (
            "{position} · {enter} 输出 · "
            "{left}/{toggle_pane} 大纲 · {up}{down} 选择 · "
            "{page_up}/{page_down} 滚动"
        ),
        "footer_no_commands": (
            "该分类没有可输出命令 · {left}/{toggle_pane} 大纲 · "
            "{page_up}/{page_down} 滚动阅读"
        ),
        "command_count": "命令 {index}/{total}",
        "mouse_off_suffix": " · 鼠标关",
        "search_outline_title": "搜索目录 {index}/{total}",
        "search_page_title": "搜索当前页面 {index}/{total}",
        "search_scope_outline": "搜索目录",
        "search_scope_page": "搜索当前页面",
        "search_empty": "输入关键词开始搜索",
        "search_no_match": "没有匹配结果",
        "search_placeholder": "  输入关键词",
        "search_hints": "  {select} 选择  {jump} 跳转  {cancel} 取消",
        "expanded": "已展开：{title}",
        "collapsed": "已折叠：{title}",
        "returned": "已返回：{title}",
        "at_root": "已在根目录",
        "expanded_all": "已展开所有大纲",
        "collapsed_all": "已折叠所有大纲",
        "reset_outline": "已重置大纲视图",
        "no_commands_scroll": "该分类没有可输出命令；可滚动阅读",
        "no_commands": "该分类没有可输出命令",
        "no_commands_now": "当前没有可输出命令",
        "no_document": "当前内容没有关联的 Markdown 文件",
        "no_reload": "当前会话未配置文档重新加载",
        "editor_failed": "无法启动编辑器 {editor}：{error}",
        "reload_failed": "编辑后重新加载失败：{error}",
        "editor_exit_reload": "编辑器退出状态 {status}；已重新加载：{path}",
        "reloaded": "已重新加载：{path}",
        "line_location": "第 {line} 行 · {location}",
        "line_only": "第 {line} 行",
        "located": "已定位：{target}",
        "focus_left": "焦点：左侧大纲",
        "focus_right": "焦点：右侧内容",
        "mouse_enabled": "鼠标已启用",
        "mouse_disabled": "鼠标已关闭；现在可用终端原生鼠标选择复制",
        "image_placeholder": "[图片] {alt}",
        "image_no_description": "无描述",
        "column_label": "列{column}",
        "read_error": "无法读取帮助文件 {path}：{error}",
        "reload_read_error": "无法重新读取帮助文件",
        "parse_error": "解析帮助文件失败：{error}",
        "no_headings": "帮助文件没有可导航的标题：{paths}",
        "reset_state_done": "已重置浏览状态：{path}",
        "reset_state_missing": "没有找到浏览状态：{path}",
        "cli_description": "Plakta：终端交互式帮助工具（curses 双栏）",
        "cli_reset_help": "删除当前 Shell 会话保存的浏览状态",
        "cli_shell_pid_help": "当前交互式 Shell 的 PID（默认使用父进程 PID）",
        "cli_md_help": "帮助 Markdown 文件路径（覆盖自动发现）",
        "config_read_error": "无法读取配置文件 {path}：{error}",
        "config_invalid": "配置文件格式无效：{path}",
    },
}


def normalize_language(value) -> str:
    """Map common language tags to a supported UI language."""
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    token = value.strip().lower().replace("_", "-")
    if token in ("zh", "zh-cn", "zh-hans", "zh-sg", "cn", "chinese"):
        return "zh-CN"
    if token in ("en", "en-us", "en-gb", "english"):
        return "en"
    return DEFAULT_LANGUAGE


def translation_template(language: str, key: str) -> str:
    catalog = TRANSLATIONS.get(language, TRANSLATIONS[DEFAULT_LANGUAGE])
    text = catalog.get(key)
    if text is None:
        text = TRANSLATIONS[DEFAULT_LANGUAGE].get(key, key)
    return text


def translate(language: str, key: str, **values) -> str:
    text = translation_template(language, key)
    try:
        return text.format(**values)
    except (KeyError, IndexError):
        return text


@dataclass
class AppConfig:
    language: str = DEFAULT_LANGUAGE
    style: StyleConfig = field(default_factory=StyleConfig)
    keys: KeyBindings = field(default_factory=KeyBindings)
    error: Optional[str] = None


def default_config() -> AppConfig:
    return AppConfig()


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".config")
    return Path(base).expanduser() / "plakta"


def config_path() -> Path:
    return config_dir() / "config.toml"


def _valid_color_value(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return -1 <= value <= 255
    if not isinstance(value, str):
        return False
    token = value.strip().lower()
    if token in ("default", "terminal", "none", "-1"):
        return True
    return bool(re.fullmatch(r"#?(?:[0-9a-f]{3}|[0-9a-f]{6})", token))


def _normalize_color_value(value, fallback):
    if not _valid_color_value(value):
        return fallback
    if isinstance(value, int):
        return value
    token = value.strip().lower()
    if token in ("default", "terminal", "none", "-1"):
        return "default"
    if not token.startswith("#"):
        token = "#" + token
    if len(token) == 4:
        token = "#" + "".join(char * 2 for char in token[1:])
    return token


def _coerce_ratio(value, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    if not (0.1 <= number <= 0.9):
        return fallback
    return number


def _coerce_min_width(value, fallback: int) -> int:
    if isinstance(value, bool):
        return fallback
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    if not (8 <= number <= 80):
        return fallback
    return number


def _coerce_symbol(value, fallback: str) -> str:
    if not isinstance(value, str) or not value:
        return fallback
    return value


def _coerce_bool(value, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("true", "yes", "on", "1"):
            return True
        if token in ("false", "no", "off", "0"):
            return False
    return fallback


def load_config(path: Optional[Path] = None) -> AppConfig:
    """Load ~/.config/plakta/config.toml, falling back per field."""
    config = default_config()
    path = Path(path).expanduser() if path is not None else config_path()
    try:
        with path.open("rb") as handle:
            data = _parse_toml(handle.read())
    except FileNotFoundError:
        return config
    except (OSError, TOMLDecodeError, ValueError, UnicodeError) as exc:
        config.error = translate(
            config.language, "config_read_error", path=path, error=exc
        )
        return config
    if not isinstance(data, dict):
        config.error = translate(
            config.language, "config_invalid", path=path
        )
        return config

    config.language = normalize_language(
        data.get("language", config.language)
    )

    style = data.get("style")
    if isinstance(style, dict):
        config.style.accent_color = _normalize_color_value(
            style.get("accent_color", config.style.accent_color),
            config.style.accent_color,
        )
        config.style.default_bg = _normalize_color_value(
            style.get("default_bg", config.style.default_bg),
            config.style.default_bg,
        )
        config.style.selected_bg = _normalize_color_value(
            style.get("selected_bg", config.style.selected_bg),
            config.style.selected_bg,
        )
        config.style.default_fg = _normalize_color_value(
            style.get("default_fg", config.style.default_fg),
            config.style.default_fg,
        )
        config.style.selected_fg = _normalize_color_value(
            style.get("selected_fg", config.style.selected_fg),
            config.style.selected_fg,
        )
        for symbol_field in (
            "selection_marker",
            "search_marker",
            "focus_marker",
            "unfocused_marker",
        ):
            setattr(
                config.style,
                symbol_field,
                _coerce_symbol(
                    style.get(symbol_field, getattr(config.style, symbol_field)),
                    getattr(config.style, symbol_field),
                ),
            )

        outline = style.get("outline")
        if isinstance(outline, dict):
            for symbol_field in ("collapsed", "expanded", "leaf"):
                setattr(
                    config.style.outline,
                    symbol_field,
                    _coerce_symbol(
                        outline.get(
                            symbol_field,
                            getattr(config.style.outline, symbol_field),
                        ),
                        getattr(config.style.outline, symbol_field),
                    ),
                )
            ratio = outline.get("ratio", outline.get("width"))
            if ratio is not None:
                config.style.outline.ratio = _coerce_ratio(
                    ratio, config.style.outline.ratio
                )
            config.style.outline.min_width = _coerce_min_width(
                outline.get(
                    "min_width", config.style.outline.min_width
                ),
                config.style.outline.min_width,
            )

        preview = style.get("preview")
        if isinstance(preview, dict):
            config.style.preview.inline_code_fg = _normalize_color_value(
                preview.get(
                    "inline_code_fg", config.style.preview.inline_code_fg
                ),
                config.style.preview.inline_code_fg,
            )
            config.style.preview.command_bold = _coerce_bool(
                preview.get(
                    "command_bold", config.style.preview.command_bold
                ),
                config.style.preview.command_bold,
            )
            for symbol_field in (
                "bullet",
                "command",
                "heading",
                "code_gutter",
                "quote_gutter",
                "rule",
            ):
                setattr(
                    config.style.preview,
                    symbol_field,
                    _coerce_symbol(
                        preview.get(
                            symbol_field,
                            getattr(config.style.preview, symbol_field),
                        ),
                        getattr(config.style.preview, symbol_field),
                    ),
                )

    keys = data.get("keys")
    if isinstance(keys, dict):
        for action, value in keys.items():
            if action not in DEFAULT_KEYS:
                continue
            normalized = normalize_key_name(value)
            if normalized:
                config.keys.values[action] = normalized
    return config


def _xterm_rgb(index: int) -> Tuple[int, int, int]:
    if index < 16:
        base = (
            (0, 0, 0),
            (128, 0, 0),
            (0, 128, 0),
            (128, 128, 0),
            (0, 0, 128),
            (128, 0, 128),
            (0, 128, 128),
            (192, 192, 192),
            (128, 128, 128),
            (255, 0, 0),
            (0, 255, 0),
            (255, 255, 0),
            (0, 0, 255),
            (255, 0, 255),
            (0, 255, 255),
            (255, 255, 255),
        )
        return base[index]
    if index < 232:
        value = index - 16
        levels = (0, 95, 135, 175, 215, 255)
        red = levels[value // 36]
        green = levels[(value % 36) // 6]
        blue = levels[value % 6]
        return red, green, blue
    gray = 8 + 10 * (index - 232)
    return gray, gray, gray


def _nearest_xterm_index(red: int, green: int, blue: int, limit: int = 256) -> int:
    best_index = 0
    best_distance = None
    for index in range(limit):
        r, g, b = _xterm_rgb(index)
        distance = (r - red) ** 2 + (g - green) ** 2 + (b - blue) ** 2
        if best_distance is None or distance < best_distance:
            best_index = index
            best_distance = distance
    return best_index


def resolve_curses_color(value, colors: int) -> int:
    """Convert a configured color to a curses color index."""
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("default", "terminal", "none"):
            return -1
        if token.startswith("#"):
            token = token[1:]
        if len(token) == 3:
            token = "".join(char * 2 for char in token)
        try:
            red = int(token[0:2], 16)
            green = int(token[2:4], 16)
            blue = int(token[4:6], 16)
        except (ValueError, IndexError):
            return -1
        limit = 256 if colors >= 256 else (16 if colors >= 16 else 8)
        return _nearest_xterm_index(red, green, blue, limit)
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 0:
            return -1
        if value < colors:
            return value
        limit = 256 if colors >= 256 else (16 if colors >= 16 else 8)
        red, green, blue = _xterm_rgb(min(value, 255))
        return _nearest_xterm_index(red, green, blue, limit)
    return -1



@dataclass
class Node:
    """One node in the help tree."""

    kind: str  # root | category | section | group | entry
    title: str
    id: str = ""
    parent: Optional["Node"] = None
    children: List["Node"] = field(default_factory=list)
    command: Optional[str] = None
    command_block: bool = False
    start: int = 0
    end: int = 0
    content: str = ""
    own_content: str = ""
    is_document: bool = False
    source_path: Optional[str] = None

    def add_child(self, child: "Node") -> "Node":
        child.parent = self
        self.children.append(child)
        return child

    def walk(self) -> Iterable["Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def ancestors(self) -> List["Node"]:
        """Return ancestors from the root down to (but excluding) this node."""
        out: List[Node] = []
        node = self.parent
        while node is not None:
            out.append(node)
            node = node.parent
        out.reverse()
        return out

    @property
    def breadcrumb(self) -> str:
        titles = [n.title for n in self.ancestors() if n.kind != "root"]
        titles.append(self.title)
        return " / ".join(titles)


def _inline_plain(inline) -> str:
    """Extract searchable/display text from an inline token."""
    parts: List[str] = []
    for child in inline.children or []:
        if child.type in ("text", "code_inline"):
            parts.append(child.content)
        elif child.type in ("softbreak", "hardbreak"):
            parts.append(" ")
        elif child.type == "image":
            parts.append(child.content or "")
    return "".join(parts).strip()


def _is_bold_only(inline) -> bool:
    """True when a paragraph is just a single bold line (a group label)."""
    depth = 0
    seen_strong = False
    for child in inline.children or []:
        if child.type == "strong_open":
            depth += 1
            seen_strong = True
        elif child.type == "strong_close":
            depth -= 1
        elif depth == 0:
            if child.type == "text" and not child.content.strip():
                continue
            if child.type in ("softbreak", "hardbreak"):
                continue
            return False
    return seen_strong and depth == 0


def _marked_command_inline(inline) -> tuple[Optional[int], bool]:
    """Return (inline-code child index, marker-present) for a marked entry.

    Only the last non-empty inline code span before the first `<!-- cmd -->`
    marker is eligible.  Code after the marker is ordinary text.
    """
    last_code: Optional[int] = None
    for index, child in enumerate(inline.children or []):
        if child.type == "html_inline" and CMD_MARKER_RE.match(
            child.content.strip()
        ):
            return last_code, True
        if child.type == "code_inline" and child.content.strip():
            last_code = index
    return None, False


def _extract_command(inline) -> Optional[str]:
    """Return the command for a marked entry, else None.

    Only entries with the explicit `<!-- cmd -->` marker are eligible.  The
    marker applies to the last inline code before it, so descriptions may
    contain other inline code without becoming output commands.
    """
    index, marked = _marked_command_inline(inline)
    if not marked:
        return None
    if index is None:
        warnings.warn(
            "Ignoring <!-- cmd --> with no preceding inline code",
            UserWarning,
            stacklevel=3,
        )
        return None
    return inline.children[index].content.strip()


def _is_command_fence(token) -> bool:
    if token.type != "fence":
        return False
    return (token.info or "").strip().lower() == COMMAND_FENCE_INFO


def _command_fence_body(token) -> str:
    """Return fenced command text, preserving internal newlines and indentation."""
    content = token.content
    if content.endswith("\n"):
        content = content[:-1]
    return content


def _command_block_title(command: str) -> str:
    for line in command.splitlines():
        if line.strip():
            return line.strip()
    return "Command block"


def _next_inline(tokens, start: int):
    for token in tokens[start + 1 :]:
        if token.type == "inline":
            return token
        if token.type in ("paragraph_close", "heading_close", "list_item_close"):
            return None
    return None


def _skip_list_item(tokens, start: int) -> int:
    """Return the index just after the matching list_item_close."""
    depth = 0
    for index in range(start, len(tokens)):
        token_type = tokens[index].type
        if token_type == "list_item_open":
            depth += 1
        elif token_type == "list_item_close":
            depth -= 1
            if depth == 0:
                return index + 1
    return len(tokens)


def _assign_ids(root: Node) -> None:
    """Assign stable, content-derived IDs used by saved """
    root.id = "root"
    seen = {}

    def visit(node: Node, path: List[str]) -> None:
        for child in node.children:
            base = child.title.strip() or child.kind
            key = ("\x1f".join(path), base)
            seen[key] = seen.get(key, 0) + 1
            component = base if seen[key] == 1 else "{0}#{1}".format(base, seen[key])
            child_path = path + [component]
            digest = hashlib.sha1(
                (child.kind + "\x1f" + "\x1f".join(child_path)).encode("utf-8")
            ).hexdigest()[:12]
            child.id = "{0}-{1}".format(child.kind[:2], digest)
            visit(child, child_path)

    visit(root, [])


def _assign_ranges(root: Node, lines: List[str]) -> None:
    """Fill content slices from source line ranges.

    Entry ranges come from their list-item source map.  Container ranges run
    from their own start to the next sibling (or the parent's end).
    """

    def visit(parent: Node, parent_end: int) -> None:
        for index, child in enumerate(parent.children):
            if child.kind != "entry":
                if index + 1 < len(parent.children):
                    child.end = parent.children[index + 1].start
                else:
                    child.end = parent_end
            child.content = "\n".join(lines[child.start : child.end]).strip()
            visit(child, child.end)
            # Content owned by this node rather than a descendant.  Search uses
            # this so a leaf match does not also match every ancestor.  Compute
            # after the recursive call, when grandchildren have their ranges.
            covered = set()
            for grandchild in child.children:
                covered.update(range(grandchild.start, grandchild.end))
            own_lines = [
                line
                for line_number, line in enumerate(
                    lines[child.start : child.end], start=child.start
                )
                if line_number not in covered
            ]
            child.own_content = "\n".join(own_lines).strip()

    root.start = 0
    root.end = len(lines)
    visit(root, root.end)


def parse_markdown(text: str) -> Node:
    """Build the help tree from Markdown source."""
    lines = text.split("\n")
    tokens = MarkdownIt().parse(text)

    root = Node(kind="root", title="Help")
    current_category: Optional[Node] = None
    current_section: Optional[Node] = None
    current_group: Optional[Node] = None

    index = 0
    while index < len(tokens):
        token = tokens[index]

        if token.type == "heading_open":
            level = int(token.tag[1])
            inline = _next_inline(tokens, index)
            title = _inline_plain(inline) if inline else ""
            if level == 2 and title:
                current_category = root.add_child(
                    Node(kind="category", title=title, start=token.map[0])
                )
                current_section = None
                current_group = None
            elif level == 3 and title:
                parent = current_category or root
                current_section = parent.add_child(
                    Node(kind="section", title=title, start=token.map[0])
                )
                current_group = None
            index += 1
            continue

        if token.type == "paragraph_open":
            inline = _next_inline(tokens, index)
            if inline is not None and _is_bold_only(inline):
                title = _inline_plain(inline)
                if title:
                    parent = current_section or current_category or root
                    current_group = parent.add_child(
                        Node(kind="group", title=title, start=token.map[0])
                    )
            index += 1
            continue

        if token.type == "fence" and _is_command_fence(token):
            body = _command_fence_body(token)
            if body.strip():
                parent = current_group or current_section or current_category or root
                start_line = token.map[0] if token.map else 0
                end_line = token.map[1] if token.map else start_line
                parent.add_child(
                    Node(
                        kind="entry",
                        title=_command_block_title(body),
                        command=body,
                        command_block=True,
                        start=start_line,
                        end=end_line,
                    )
                )
            index += 1
            continue

        if token.type == "list_item_open":
            inline = _next_inline(tokens, index)
            if inline is not None:
                title = _inline_plain(inline)
                if title:
                    parent = current_group or current_section or current_category or root
                    parent.add_child(
                        Node(
                            kind="entry",
                            title=title,
                            command=_extract_command(inline),
                            start=token.map[0],
                            end=token.map[1],
                        )
                    )
            index = _skip_list_item(tokens, index)
            continue

        index += 1

    _assign_ranges(root, lines)
    _assign_ids(root)
    return root


def _first_h1_title(text: str) -> str:
    """Return the first level-1 heading title, or an empty string."""
    tokens = MarkdownIt().parse(text)
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.type == "heading_open" and token.tag == "h1":
            inline = _next_inline(tokens, index)
            return _inline_plain(inline) if inline else ""
        index += 1
    return ""


def _own_content_range(node: Node, lines: List[str]) -> str:
    """Content owned by node instead of its descendants, by source line."""
    covered = set()
    for child in node.children:
        covered.update(range(child.start, child.end))
    return "\n".join(
        line
        for line_number, line in enumerate(lines)
        if node.start <= line_number < node.end and line_number not in covered
    ).strip()


def parse_markdown_documents(
    documents: Sequence[Tuple[str, str]],
    source_paths: Optional[Sequence[Optional[str]]] = None,
) -> Node:
    """Build a tree where every document is its own top-level category.

    ``documents`` is a sequence of ``(fallback_title, text)`` pairs.  The first
    ``#`` heading wins; otherwise the caller-provided fallback (normally the
    file stem) is used.  Content is parsed independently per document, so
    identical headings in different files never merge.  ``source_paths`` keeps
    each wrapper bound to the file it came from for editing and reloads.
    """
    root = Node(kind="root", title="Help")
    for index, (fallback_title, text) in enumerate(documents):
        lines = text.split("\n")
        # Skip leading blank lines so the node's source start still lines up
        # with the rendered content's token line numbers.
        start = next(
            (index for index, line in enumerate(lines) if line.strip()), 0
        )
        document_root = parse_markdown(text)
        source_path = None
        if source_paths is not None and index < len(source_paths):
            source_path = source_paths[index]
            if source_path is not None:
                source_path = str(source_path)
        category = Node(
            kind="category",
            title=_first_h1_title(text) or fallback_title,
            start=start,
            end=len(lines),
            content="\n".join(lines[start:]).strip(),
            is_document=True,
            source_path=source_path,
        )
        for child in document_root.children:
            category.add_child(child)
        category.own_content = _own_content_range(category, lines)
        root.add_child(category)
    _assign_ids(root)
    return root


def document_node(node: Optional[Node]) -> Optional[Node]:
    """Return the document wrapper containing node, if any."""
    current = node
    while current is not None:
        if current.is_document:
            return current
        current = current.parent
    return None


def document_source_path(node: Optional[Node]) -> Optional[str]:
    document = document_node(node)
    return document.source_path if document is not None else None


def node_locator(node: Optional[Node]) -> Tuple[Optional[str], Tuple[Tuple[str, str], ...]]:
    """Identify a node by source file plus its relative title path."""
    document = document_node(node)
    if document is None or node is None:
        return None, ()
    path: List[Tuple[str, str]] = []
    current: Optional[Node] = node
    while current is not None and current is not document:
        path.append((current.kind, current.title))
        current = current.parent
    path.reverse()
    return document.source_path, tuple(path)


def find_document_by_source(root: Node, source_path: Optional[str]) -> Optional[Node]:
    if not source_path:
        return None
    for child in root.children:
        if child.is_document and child.source_path == source_path:
            return child
    return None


def find_node_by_locator(
    root: Node, locator: Tuple[Optional[str], Tuple[Tuple[str, str], ...]]
) -> Optional[Node]:
    source_path, path = locator
    current = find_document_by_source(root, source_path)
    if current is None:
        return None
    for kind, title in path:
        match = next(
            (
                child
                for child in current.children
                if child.kind == kind and child.title == title
            ),
            None,
        )
        if match is None:
            return None
        current = match
    return current


def iter_nodes(root: Node) -> Iterable[Node]:
    """Public helper: iterate every non-root node."""
    for node in root.walk():
        if node.kind != "root":
            yield node

# ---------- Navigation ----------
"""Tree visibility, focus, expansion and cursor helpers.

Two navigation gestures are intentionally different:

* Enter on a container enters it: the view is focused on that node and only
  its children are shown.  This is a drill-down, not an inline expansion.
* Right expands a container in place inside the current focused view.

The TUI flattens the currently visible nodes for drawing.  Groups are always
expanded and act as labels.
"""


from typing import Iterable, List, Optional, Set, Tuple


CONTAINER_KINDS = ("category", "section", "group")


def default_expanded(root: Node) -> Set[str]:
    """Initial view: expand each document wrapper to show its level-2 headings.

    Only file/document wrapper nodes are expanded.  Their ``##`` categories
    remain collapsed, so the outline opens at the second heading level instead
    of showing every section immediately.
    """
    return {
        node.id
        for node in root.children
        if node.is_document and node.children
    }


def resolve_focus(root: Node, focus_id: Optional[str]) -> Node:
    """Return the node whose children should be shown (root = top level)."""
    if not focus_id or focus_id == root.id:
        return root
    node = find_node(root, focus_id)
    if node is None or node.kind == "entry":
        return root
    return node


def focus_parent(focus: Node, root: Node) -> Node:
    if focus is None or focus.kind == "root":
        return root
    parent = focus.parent
    if parent is None or parent.kind == "root":
        return root
    return parent


def children_of(root: Node, focus: Optional[Node] = None) -> List[Node]:
    parent = focus if focus is not None and focus.kind != "root" else root
    return parent.children


def first_selectable(root: Node, focus: Optional[Node] = None) -> Optional[Node]:
    children = children_of(root, focus)
    return children[0] if children else None


def find_node(root: Node, node_id: Optional[str]) -> Optional[Node]:
    if not node_id:
        return None
    for node in root.walk():
        if node.id == node_id:
            return node
    return None


def visible_nodes(
    root: Node, expanded: Set[str], focus: Optional[Node] = None
) -> List[Tuple[Node, int]]:
    """Return (node, depth) pairs for the current focused view."""
    parent = focus if focus is not None and focus.kind != "root" else root
    result: List[Tuple[Node, int]] = []

    def visit(current: Node, depth: int) -> None:
        for child in current.children:
            result.append((child, depth))
            if child.kind == "group" or child.id in expanded:
                visit(child, depth + 1)

    visit(parent, 0)
    return result


def reveal(node: Node, expanded: Set[str]) -> Set[str]:
    """Expand every container ancestor so the node becomes visible."""
    for ancestor in node.ancestors():
        if ancestor.kind in CONTAINER_KINDS:
            expanded.add(ancestor.id)
    return expanded


def reveal_under(node: Node, focus: Node, expanded: Set[str]) -> Set[str]:
    """Expand ancestors between focus and node, not the focus itself.

    In a focused view the focus node is not displayed, so expanding it only
    pollutes saved state (and would make it open when returning to the parent).
    """
    for ancestor in node.ancestors():
        if ancestor is focus:
            continue
        if ancestor.kind in CONTAINER_KINDS and is_descendant(ancestor, focus):
            expanded.add(ancestor.id)
    return expanded


def is_descendant(node: Node, ancestor: Node) -> bool:
    if node is ancestor:
        return True
    return ancestor in node.ancestors()


def is_expanded(node: Node, expanded: Set[str]) -> bool:
    return node.id in expanded


def can_expand(node: Node) -> bool:
    return bool(node.children)


def expand(node: Node, expanded: Set[str]) -> None:
    if node.children:
        expanded.add(node.id)


def collapse(node: Node, expanded: Set[str]) -> bool:
    """Collapse a category/section.  Return True if something changed."""
    if node.kind in ("category", "section") and node.id in expanded:
        expanded.discard(node.id)
        return True
    return False


def parent_target(node: Node) -> Optional[Node]:
    parent = node.parent
    if parent is None or parent.kind == "root":
        return None
    return parent


def visible_index(visible: List[Tuple[Node, int]], node: Optional[Node]) -> int:
    if node is None:
        return 0
    for index, (candidate, _depth) in enumerate(visible):
        if candidate.id == node.id:
            return index
    return 0


def all_nodes(root: Node) -> Iterable[Node]:
    for node in root.walk():
        if node.kind != "root":
            yield node


# Only headings are navigation categories in the two-pane layout.  Groups and
# list entries are rendered in the right-hand content pane instead.
HEADING_KINDS = ("category", "section")


def visible_nav_nodes(
    root: Node, expanded: Set[str]
) -> List[Tuple[Node, int]]:
    """Return (heading, depth) pairs for the left navigation tree."""
    result: List[Tuple[Node, int]] = []

    def visit(parent: Node, depth: int) -> None:
        for child in parent.children:
            if child.kind not in HEADING_KINDS:
                continue
            result.append((child, depth))
            if child.id in expanded:
                visit(child, depth + 1)

    visit(root, 0)
    return result


def heading_parent(node: Optional[Node]) -> Optional[Node]:
    """Return the nearest heading ancestor, or None when already at root."""
    if node is None:
        return None
    current = node.parent
    while current is not None:
        if current.kind in HEADING_KINDS:
            return current
        current = current.parent
    return None


def heading_ancestor(node: Optional[Node]) -> Optional[Node]:
    """Return node itself or its nearest heading ancestor."""
    current = node
    while current is not None:
        if current.kind in HEADING_KINDS:
            return current
        current = current.parent
    return None


def expand_heading_path(node: Node, expanded: Set[str]) -> None:
    """Expand heading ancestors so a located heading is visible in the tree."""
    current = node.parent
    while current is not None:
        if current.kind in HEADING_KINDS:
            expanded.add(current.id)
        current = current.parent

# ---------- Search ----------
"""Case-insensitive fuzzy search over the in-memory help tree."""


import re
from typing import List, Optional, Tuple


_CMD_MARKER_RE = re.compile(r"[ \t]*<!--[ \t]*cmd[ \t]*-->[ \t]*", re.IGNORECASE)


def _one_line(value: str) -> str:
    return " ".join(value.replace("\t", " ").split())


def _haystack(node: Node) -> str:
    body = _CMD_MARKER_RE.sub(" ", node.own_content)
    return _one_line(node.title + " " + body)


def fuzzy_score(query: str, text: str) -> Optional[int]:
    """Return a score when query is a subsequence of text, else None.

    Scores reward consecutive characters and matches at word boundaries.  The
    comparison is always case-insensitive.
    """
    q = query.casefold()
    t = text.casefold()
    if not q:
        return 0
    position = 0
    previous = -2
    score = 0
    for char in q:
        found = t.find(char, position)
        if found < 0:
            return None
        score += 10
        if found == previous + 1:
            score += 15
        if found == 0 or t[found - 1] in " \t\n/:_-.,;|()[]{}":
            score += 8
        previous = found
        position = found + 1
    # Prefer shorter haystacks when scores are otherwise close.
    return score - min(len(t) // 40, 20)


def _searchable_nodes(root: Node) -> List[Tuple[Node, str]]:
    return [
        (node, node.breadcrumb)
        for node in root.walk()
        if node.kind != "root"
    ]


def search_nodes(root: Node, query: str) -> List[Tuple[Node, str]]:
    """Return (node, breadcrumb) results sorted by fuzzy relevance."""
    entries = _searchable_nodes(root)
    if not query.strip():
        return entries

    scored = []
    for index, (node, breadcrumb) in enumerate(entries):
        body_score = fuzzy_score(query, _haystack(node))
        breadcrumb_score = fuzzy_score(query, breadcrumb)
        if body_score is None and breadcrumb_score is None:
            continue
        total = (body_score or 0) + (breadcrumb_score or 0) // 4
        scored.append((total, index, node, breadcrumb))

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(node, breadcrumb) for _score, _index, node, breadcrumb in scored]


def search_headings(root: Node, query: str) -> List[Tuple[Node, str]]:
    """Fuzzy-search only heading titles and their breadcrumb paths."""
    if not query.strip():
        return []
    entries = [
        (node, node.breadcrumb)
        for node in root.walk()
        if node.kind in HEADING_KINDS
    ]
    scored = []
    for index, (node, breadcrumb) in enumerate(entries):
        title_score = fuzzy_score(query, node.title)
        if title_score is None:
            continue
        scored.append((title_score, index, node, breadcrumb))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [(node, breadcrumb) for _score, _index, node, breadcrumb in scored]

# ---------- State ----------
"""Per-shell-session browse state.

State is saved under ~/.cache/plakta/sessions and keyed by the interactive
shell's PID, so different SSH windows do not overwrite each other.  No daemon or
database is involved.

Version 3 stores the two-pane UI state: left-tree cursor/expansion, which pane
has focus, the selected command, and the right-pane scroll offset.  Older
versions are ignored so an upgrade starts with the requested collapsed tree.
"""


import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Set, Tuple


STATE_VERSION = 4
_SAFE_ID_RE = re.compile(r"[^0-9A-Za-z_.-]")


@dataclass
class UiState:
    expanded: Set[str] = field(default_factory=set)
    cursor: Optional[str] = None
    pane: str = "left"
    command: Optional[str] = None
    scroll: int = 0
    left_offset: int = 0


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    if base:
        return Path(base).expanduser() / "plakta"
    return Path.home() / ".cache" / "plakta"


def state_dir() -> Path:
    return cache_dir() / "sessions"


def parsed_cache_dir() -> Path:
    return cache_dir() / "parsed"


def state_filename(shell_pid: Optional[object]) -> str:
    if shell_pid is None or str(shell_pid).strip() == "":
        return "state-default.json"
    safe = _SAFE_ID_RE.sub("_", str(shell_pid).strip())
    return "state-{0}.json".format(safe)


def state_path(shell_pid: Optional[object]) -> Path:
    return state_dir() / state_filename(shell_pid)


def load_state(path: Path, root: Node, md_hash: str) -> UiState:
    """Restore the two-pane UI state, falling back safely on bad data."""
    state = UiState(expanded=default_expanded(root))
    heading_ids = {
        node.id for node in root.walk() if node.kind in HEADING_KINDS
    }
    all_ids = {node.id for node in root.walk() if node.kind != "root"}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = None

    if (
        isinstance(data, dict)
        and data.get("version") == STATE_VERSION
        and data.get("md_hash") == md_hash
    ):
        raw_expanded = data.get("expanded", [])
        if isinstance(raw_expanded, list):
            state.expanded = {
                str(item) for item in raw_expanded if str(item) in heading_ids
            }

        cursor_id = str(data.get("cursor") or "")
        cursor_node = find_node(root, cursor_id)
        if cursor_node is not None and cursor_node.kind in HEADING_KINDS:
            expand_heading_path(cursor_node, state.expanded)
            state.cursor = cursor_node.id

        pane = data.get("pane")
        if pane in ("left", "right"):
            state.pane = str(pane)

        command = data.get("command")
        if isinstance(command, str) and command in all_ids:
            state.command = command

        scroll = data.get("scroll", 0)
        if isinstance(scroll, int) and scroll >= 0:
            state.scroll = scroll
        left_offset = data.get("left_offset", 0)
        if isinstance(left_offset, int) and left_offset >= 0:
            state.left_offset = left_offset

    visible = visible_nav_nodes(root, state.expanded)
    visible_ids = {node.id for node, _depth in visible}
    if state.cursor not in visible_ids:
        state.cursor = visible[0][0].id if visible else None
    return state


def save_state(
    path: Path,
    root: Node,
    expanded: Set[str],
    cursor: Optional[str],
    md_hash: str,
    pane: str = "left",
    command: Optional[str] = None,
    scroll: int = 0,
    left_offset: int = 0,
) -> None:
    """Atomically persist two-pane state; failures must not break the tool."""
    heading_ids = {
        node.id for node in root.walk() if node.kind in HEADING_KINDS
    }
    all_ids = {node.id for node in root.walk() if node.kind != "root"}
    payload = {
        "version": STATE_VERSION,
        "md_hash": md_hash,
        "expanded": sorted(item for item in expanded if item in heading_ids),
        "cursor": cursor if cursor in heading_ids else None,
        "pane": pane if pane in ("left", "right") else "left",
        "command": command if command in all_ids else None,
        "scroll": max(0, int(scroll)),
        "left_offset": max(0, int(left_offset)),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_name, path)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
    except OSError:
        # A read-only home directory should not make the help tool unusable.
        pass


def reset_state(shell_pid: Optional[object]) -> bool:
    path = state_path(shell_pid)
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


_STATE_FILE_RE = re.compile(r"^state-(?P<pid>[0-9]+)\.json$")


def _pid_alive(pid: int) -> bool:
    """Best-effort liveness probe for a saved session's owning shell PID."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OverflowError, ValueError):
        # Exists but belongs to another user, or is not a valid PID range.
        return True
    except OSError:
        # Any other failure must not cause us to delete a possibly live file.
        return True
    return True


def prune_states(
    current_pid: Optional[object] = None,
    cache: Optional[Path] = None,
) -> int:
    """Delete per-session state files whose owning shell has exited.

    Each interactive shell owns one ``state-<pid>.json`` and nothing else ever
    removes it, so they accumulate silently over time.  Only files whose PID
    is provably gone are removed, which keeps the position of long-lived shells
    (tmux/SSH) that simply have not opened plakta recently.  The current
    session's file, ``state-default.json`` and non-PID names are never touched.
    Failures are ignored so a read-only cache directory stays harmless.
    """
    directory = cache if cache is not None else state_dir()
    protected = None
    if current_pid is not None and str(current_pid).strip():
        protected = state_filename(current_pid)
    try:
        entries = list(directory.glob("state-*.json"))
    except OSError:
        return 0
    removed = 0
    for path in entries:
        if protected is not None and path.name == protected:
            continue
        match = _STATE_FILE_RE.match(path.name)
        if match is None:
            continue
        if _pid_alive(int(match.group("pid"))):
            continue
        try:
            path.unlink()
        except OSError:
            continue
        removed += 1
    return removed

# ---------- Markdown cleanup ----------

import re


# Only consume spaces/tabs around the marker.  Using \s here would also eat the
# newline at the end of each list item and merge the whole list into a paragraph.
_CMD_MARKER_RE = re.compile(r"[ \t]*<!--[ \t]*cmd[ \t]*-->[ \t]*", re.IGNORECASE)


def clean_markdown(text: str) -> str:
    return _CMD_MARKER_RE.sub(" ", text).strip()

# ---------- Content rendering ----------
"""Turn one node's Markdown slice into styled screen lines.

The right pane is not a second data model for commands.  It is a lightweight
presentation of the original Markdown: headings, bold group labels, list
entries, inline code and fenced blocks all keep their place and order.  The
only extra information attached to a rendered line is the id of the command
entry it belongs to, which lets the cursor select output commands without
inventing a separate command-details structure.
"""


@dataclass
class Span:
    text: str
    style: str = "text"


@dataclass
class ContentLine:
    spans: List[Span] = field(default_factory=list)
    kind: str = "text"
    command_id: Optional[str] = None


# CommonMark plus the GitHub-flavoured pieces that are useful in a terminal.
# Linkify is intentionally not enabled: it needs an extra dependency and the
# content is rendered as plain text anyway.
_CONTENT_MD = MarkdownIt("commonmark").enable(["table", "strikethrough"])


def char_cells(char: str) -> int:
    """Approximate terminal cell width without an extra dependency."""
    if unicodedata.combining(char):
        return 0
    if unicodedata.east_asian_width(char) in ("W", "F"):
        return 2
    return 1


def text_cells(text: str) -> int:
    return sum(char_cells(char) for char in text)


def truncate_cells(text: str, max_cells: int) -> str:
    if max_cells <= 0:
        return ""
    used = 0
    out: List[str] = []
    for char in text:
        width = char_cells(char)
        if used + width > max_cells:
            break
        out.append(char)
        used += width
    return "".join(out)


def tail_truncate_cells(text: str, max_cells: int) -> str:
    """Keep the end of a path/title, prefixing an ellipsis when clipped."""
    if max_cells <= 1:
        return ""
    budget = max_cells - 1
    used = 0
    chars: List[str] = []
    for char in reversed(text):
        width = char_cells(char)
        if used + width > budget:
            break
        chars.append(char)
        used += width
    return "…" + "".join(reversed(chars))


def inline_spans(
    inline,
    base_style: str = "text",
    language: str = DEFAULT_LANGUAGE,
    command_index: Optional[int] = None,
) -> List[Span]:
    """Convert a markdown-it inline token into styled spans."""
    spans: List[Span] = []
    bold = 0
    italic = 0
    strike = 0
    link = 0
    for child_index, child in enumerate(inline.children or []):
        if child.type == "text":
            if bold:
                style = "bold"
            elif strike:
                style = "strike"
            elif link:
                style = "link"
            elif italic:
                style = "italic"
            else:
                style = base_style
            spans.append(Span(child.content, style))
        elif child.type == "code_inline":
            style = (
                "command_inline"
                if command_index is not None and child_index == command_index
                else "inline"
            )
            spans.append(Span(child.content, style))
        elif child.type == "strong_open":
            bold += 1
        elif child.type == "strong_close":
            bold = max(0, bold - 1)
        elif child.type == "em_open":
            italic += 1
        elif child.type == "em_close":
            italic = max(0, italic - 1)
        elif child.type == "s_open":
            strike += 1
        elif child.type == "s_close":
            strike = max(0, strike - 1)
        elif child.type == "link_open":
            link += 1
        elif child.type == "link_close":
            link = max(0, link - 1)
        elif child.type in ("softbreak", "hardbreak"):
            spans.append(Span(" ", base_style))
        elif child.type == "image":
            alt = child.content or translate(
                language, "image_no_description"
            )
            spans.append(
                Span(
                    translate(language, "image_placeholder", alt=alt),
                    "muted",
                )
            )
        elif child.type == "html_inline":
            # Markers are stripped from the source before rendering, but skip
            # any stray raw HTML so it never looks like content.
            continue
    return spans


def _spans_to_chars(spans: List[Span]) -> List[Tuple[str, str]]:
    chars: List[Tuple[str, str]] = []
    for span in spans:
        for char in span.text:
            chars.append((char, span.style))
    return chars


def _chars_to_spans(chars: List[Tuple[str, str]]) -> List[Span]:
    spans: List[Span] = []
    for char, style in chars:
        if spans and spans[-1].style == style:
            spans[-1].text += char
        else:
            spans.append(Span(char, style))
    return spans


def wrap_spans(
    spans: List[Span],
    width: int,
    hard: bool = False,
    min_break: int = 0,
) -> List[List[Span]]:
    """Greedy cell-aware wrap.  CJK characters break per character.

    ``min_break`` prevents breaking at the space inside a list prefix (for
    example the space in ``• ``), which would otherwise leave a line with only
    the bullet and move the text to the next line.
    """
    width = max(1, width)
    chars = _spans_to_chars(spans)
    lines: List[List[Tuple[str, str]]] = []
    line: List[Tuple[str, str]] = []
    line_width = 0
    last_space = -1

    def flush_at_space(position: int) -> None:
        nonlocal line, line_width, last_space
        left = line[:position]
        right = line[position + 1 :]
        lines.append(left)
        line = right
        line_width = sum(char_cells(c) for c, _s in line)
        last_space = -1
        for index, (candidate, _style) in enumerate(line):
            if candidate.isspace():
                last_space = index

    for char, style in chars:
        if char == "\n":
            lines.append(line)
            line = []
            line_width = 0
            last_space = -1
            continue
        char_width = char_cells(char)
        if line and line_width + char_width > width:
            if not hard and char.isspace():
                lines.append(line)
                line = []
                line_width = 0
                last_space = -1
                continue
            break_pos = -1
            if not hard and last_space >= 0:
                for candidate in range(last_space, 0, -1):
                    if not line[candidate][0].isspace():
                        continue
                    left_width = sum(
                        char_cells(c) for c, _s in line[:candidate]
                    )
                    if left_width >= min_break:
                        break_pos = candidate
                        break
            if break_pos >= 0:
                flush_at_space(break_pos)
            else:
                lines.append(line)
                line = []
                line_width = 0
                last_space = -1
        line.append((char, style))
        line_width += char_width
        if char.isspace():
            last_space = len(line) - 1

    if line or not lines:
        lines.append(line)
    return [_chars_to_spans(item) for item in lines]


def _append_blank(lines: List[ContentLine]) -> None:
    if lines and lines[-1].kind != "blank":
        lines.append(ContentLine([], "blank"))


def _next_item_inline(tokens, start: int):
    """First inline owned by this list item, not a nested list's inline."""
    for token in tokens[start + 1 :]:
        if token.type == "inline":
            return token
        if token.type in (
            "paragraph_close",
            "heading_close",
            "list_item_close",
            "bullet_list_open",
            "ordered_list_open",
        ):
            return None
    return None


def _advance_past_first_paragraph(tokens, start: int) -> int:
    """Advance past the item's first paragraph but keep nested lists."""
    index = start + 1
    seen_paragraph = False
    while index < len(tokens):
        token_type = tokens[index].type
        if token_type == "paragraph_open":
            seen_paragraph = True
        elif seen_paragraph and token_type == "paragraph_close":
            return index + 1
        elif token_type == "list_item_close":
            return index
        index += 1
    return index


def _strip_span_prefix(spans: List[Span], count: int) -> List[Span]:
    """Remove the first ``count`` characters, used for GFM task markers."""
    remaining = count
    result: List[Span] = []
    for span in spans:
        if remaining <= 0:
            result.append(span)
        elif len(span.text) <= remaining:
            remaining -= len(span.text)
        else:
            result.append(Span(span.text[remaining:], span.style))
            remaining = 0
    return result




def _render_table(
    tokens,
    start: int,
    width: int,
    lines: List[ContentLine],
    language: str = DEFAULT_LANGUAGE,
) -> int:
    """Render a GitHub table as a compact text grid.  Return the next index."""
    rows: List[Tuple[List[str], bool]] = []
    current: List[str] = []
    in_header = False
    index = start + 1

    while index < len(tokens):
        token = tokens[index]
        if token.type == "table_close":
            index += 1
            break
        if token.type == "thead_open":
            in_header = True
        elif token.type == "thead_close":
            in_header = False
        elif token.type == "tr_open":
            current = []
        elif token.type == "tr_close":
            rows.append((current, in_header))
            current = []
        elif token.type in ("th_open", "td_open"):
            inline = _next_inline(tokens, index)
            cell = _inline_plain(inline) if inline is not None else ""
            current.append(" ".join(cell.split()))
        index += 1

    if not rows:
        return index

    columns = max(len(row) for row, _header in rows)
    normalized = [
        (list(row) + [""] * (columns - len(row)), header)
        for row, header in rows
    ]
    widths = [
        max(1, max(text_cells(row[column]) for row, _header in normalized))
        for column in range(columns)
    ]

    total = sum(widths) + 3 * max(0, columns - 1)
    if total > width:
        # A grid would truncate cells badly in a narrow pane.  Fall back to a
        # readable key/value layout that keeps every cell's full text.
        header_row, has_header = normalized[0]
        labels = (
            list(header_row)
            if has_header
            else [
                translate(language, "column_label", column=column + 1)
                for column in range(columns)
            ]
        )
        data_rows = normalized[1:] if has_header else normalized
        _append_blank(lines)
        for row_number, (row, _is_header) in enumerate(data_rows):
            if row_number:
                _append_blank(lines)
            for column, text in enumerate(row):
                if not text:
                    continue
                label = labels[column] if column < len(labels) else ""
                line_spans = [
                    Span((label + ": ") if label else "", "bold"),
                    Span(text, "text"),
                ]
                for wrapped in wrap_spans(line_spans, width):
                    lines.append(ContentLine(wrapped, "table"))
        _append_blank(lines)
        return index

    _append_blank(lines)
    for row_index, (row, is_header) in enumerate(normalized):
        spans: List[Span] = []
        for column, text in enumerate(row):
            cell = truncate_cells(text, widths[column])
            padded = cell + " " * max(0, widths[column] - text_cells(cell))
            spans.append(Span(padded, "bold" if is_header else "text"))
            if column < columns - 1:
                spans.append(Span(" │ ", "muted"))
        lines.append(ContentLine(spans, "table"))
        if row_index == 0 and is_header:
            separator: List[Span] = []
            for column, column_width in enumerate(widths):
                separator.append(Span("─" * column_width, "muted"))
                if column < columns - 1:
                    separator.append(Span("─┼─", "muted"))
            lines.append(ContentLine(separator, "table"))
    _append_blank(lines)
    return index


def build_content_lines(
    node: Optional[Node],
    width: int,
    bullet: str = "•",
    style: Optional[StyleConfig] = None,
    language: str = DEFAULT_LANGUAGE,
) -> List[ContentLine]:
    """Render a node's Markdown slice into wrapped, styled lines."""
    if node is None:
        return []
    markers = style if style is not None else StyleConfig()
    bullet = markers.preview.bullet if style is not None else (bullet or "•")
    command_marker = markers.preview.command or "$"
    heading_marker = markers.preview.heading or "▎"
    code_gutter = markers.preview.code_gutter or "│"
    quote_gutter = markers.preview.quote_gutter or "│"
    rule_marker = markers.preview.rule or "─"
    width = max(10, width)
    # Keep the inline <!-- cmd --> markers during rendering so the renderer can
    # map the marker to the correct inline code span. inline_spans() skips raw
    # HTML, so the markers themselves remain invisible.
    source = node.content.replace("\t", "    ")
    if not source:
        source = node.title
    tokens = _CONTENT_MD.parse(source)

    entry_by_start: Dict[int, Node] = {}
    for candidate in node.walk():
        if candidate.kind == "entry":
            entry_by_start[candidate.start] = candidate

    lines: List[ContentLine] = []
    quote_depth = 0
    skipped_own_heading = False
    list_stack: List[Dict[str, object]] = []
    index = 0

    while index < len(tokens):
        token = tokens[index]

        if token.type == "heading_open":
            inline = _next_inline(tokens, index)
            own_heading = (
                inline is not None
                and not skipped_own_heading
                and token.map is not None
                and token.map[0] == 0
                and _inline_plain(inline) == node.title.strip()
            )
            if own_heading:
                # The breadcrumb/frame title already shows the selected node;
                # do not repeat its own Markdown heading in the body.
                skipped_own_heading = True
            elif inline is not None:
                _append_blank(lines)
                line_spans = [Span(heading_marker + " ", "accent")] + inline_spans(inline, "heading", language)
                for wrapped in wrap_spans(line_spans, width):
                    lines.append(ContentLine(wrapped, "heading"))
            index += 1
            continue

        if token.type == "paragraph_open":
            inline = _next_inline(tokens, index)
            if inline is not None:
                if _is_bold_only(inline):
                    _append_blank(lines)
                    for wrapped in wrap_spans(
                        inline_spans(inline, "group", language), width
                    ):
                        lines.append(ContentLine(wrapped, "group"))
                else:
                    _append_blank(lines)
                    line_spans = inline_spans(inline, "text", language)
                    if quote_depth:
                        line_spans = [
                            Span((quote_gutter + " ") * quote_depth, "muted")
                        ] + line_spans
                    for wrapped in wrap_spans(line_spans, width):
                        lines.append(ContentLine(wrapped, "text"))
            index += 1
            continue

        if token.type in ("bullet_list_open", "ordered_list_open"):
            start_number = 1
            if token.type == "ordered_list_open" and token.attrs:
                raw_start = token.attrs.get("start")
                if raw_start is not None:
                    try:
                        start_number = int(raw_start)
                    except (TypeError, ValueError):
                        start_number = 1
            list_stack.append(
                {
                    "ordered": token.type == "ordered_list_open",
                    "next": start_number,
                }
            )
            index += 1
            continue

        if token.type in ("bullet_list_close", "ordered_list_close"):
            if list_stack:
                list_stack.pop()
            index += 1
            continue

        if token.type == "list_item_open":
            inline = _next_item_inline(tokens, index)
            if inline is not None:
                depth = max(0, (token.level - 1) // 2)
                indent = "  " * depth
                context = list_stack[-1] if list_stack else {"ordered": False, "next": 1}
                if context["ordered"]:
                    marker = "{0}. ".format(context["next"])
                    context["next"] = int(context["next"]) + 1
                else:
                    marker = bullet + " "

                relative_start = token.map[0] if token.map else -1
                entry = entry_by_start.get(node.start + relative_start)
                command_id = entry.id if entry is not None and entry.command else None
                plain = _inline_plain(inline)
                task_marker: Optional[str] = None
                if plain.startswith("[ ] "):
                    task_marker = "☐ "
                elif plain[:4].lower() == "[x] ":
                    task_marker = "☑ "

                if command_id:
                    prefix = Span(indent + command_marker + " ", "command")
                    command_index = _marked_command_inline(inline)[0]
                    item_spans = inline_spans(
                        inline,
                        "text",
                        language,
                        command_index=command_index,
                    )
                elif task_marker is not None:
                    prefix = Span(indent + task_marker, "muted")
                    item_spans = _strip_span_prefix(
                        inline_spans(inline, "text", language), 4
                    )
                else:
                    prefix = Span(indent + marker, "muted")
                    item_spans = inline_spans(inline, "text", language)

                line_spans = [prefix] + item_spans
                min_break = text_cells(prefix.text) + 1
                for wrapped in wrap_spans(
                    line_spans, width, min_break=min_break
                ):
                    lines.append(ContentLine(wrapped, "item", command_id))
                index = _advance_past_first_paragraph(tokens, index)
            else:
                index += 1
            continue

        if token.type == "table_open":
            index = _render_table(tokens, index, width, lines, language)
            continue

        if token.type in ("fence", "code_block"):
            _append_blank(lines)
            relative_start = token.map[0] if token.map else -1
            entry = entry_by_start.get(node.start + relative_start)
            command_block = (
                entry is not None
                and entry.command_block
                and bool(entry.command)
            )
            command_id = entry.id if command_block else None
            content = token.content.rstrip("\n")
            for line_index, code_line in enumerate(content.split("\n")):
                if command_block:
                    prefix_text = (
                        command_marker if line_index == 0 else code_gutter
                    )
                    line_spans = [
                        Span(prefix_text + " ", "command"),
                        Span(code_line, "command_inline"),
                    ]
                else:
                    line_spans = [
                        Span(code_gutter + " ", "muted"),
                        Span(code_line, "code"),
                    ]
                for wrapped in wrap_spans(line_spans, width, hard=True):
                    lines.append(ContentLine(wrapped, "code", command_id))
            index += 1
            continue

        if token.type == "blockquote_open":
            quote_depth += 1
        elif token.type == "blockquote_close":
            quote_depth = max(0, quote_depth - 1)
        elif token.type == "hr":
            _append_blank(lines)
            lines.append(
                ContentLine(
                    [Span(rule_marker * min(width, 24), "muted")], "rule"
                )
            )
        index += 1

    while lines and lines[-1].kind == "blank":
        lines.pop()
    return lines

# ---------- TUI ----------
"""Curses-based two-pane TUI.

The left pane is a tree of Markdown headings.  The right pane is a faithful,
scrollable rendering of the selected heading's Markdown slice.  Focus is
independent: the left pane moves the heading cursor, while the right pane moves
only between output commands.

Ctrl+S turns the bottom status row into a scoped search input.  Results replace
only the searched pane; the layout and the other pane stay visible.  Esc
restores the pre-search snapshot.  `e` suspends curses, edits the current
document in `$EDITOR`, then reparses it and restores the browse position.
"""


import curses
import locale
import os
import sys
import time
from dataclasses import dataclass
from typing import List, Optional, Set, Tuple


HEADER_HINT = "Tab Focus  e Edit  Ctrl+S Search  Ctrl+R Reset  Esc Quit"

_KEYCODE_NAMES = {
    curses.KEY_UP: "up",
    curses.KEY_DOWN: "down",
    curses.KEY_LEFT: "left",
    curses.KEY_RIGHT: "right",
    curses.KEY_HOME: "home",
    curses.KEY_END: "end",
    curses.KEY_PPAGE: "pageup",
    curses.KEY_NPAGE: "pagedown",
    curses.KEY_ENTER: "enter",
    curses.KEY_BACKSPACE: "backspace",
    curses.KEY_DC: "delete",
    curses.KEY_IC: "insert",
}
for _function_number in range(1, 13):
    _function_key = getattr(curses, "KEY_F{0}".format(_function_number), None)
    if _function_key is not None:
        _KEYCODE_NAMES[_function_key] = "f{0}".format(_function_number)
del _function_number, _function_key


def key_token(key) -> Optional[str]:
    """Normalize a curses key value into a config key token."""
    if isinstance(key, int):
        if key == 9:
            return "tab"
        if key in (10, 13):
            return "enter"
        if key == 27:
            return "esc"
        if key == 127:
            return "backspace"
        return _KEYCODE_NAMES.get(key)
    if not isinstance(key, str):
        return None
    if key == "\x1b":
        return "esc"
    if key == "\t":
        return "tab"
    if key in ("\n", "\r"):
        return "enter"
    if key in ("\b", "\x7f"):
        return "backspace"
    if key == "\x00":
        return "ctrl+space"
    if len(key) == 1:
        code = ord(key)
        if 1 <= code <= 26:
            return "ctrl+" + chr(ord("a") + code - 1)
        if key == " ":
            return "space"
        return key.lower()
    return None


_KEY_LABELS = {
    "esc": "Esc",
    "tab": "Tab",
    "enter": "Enter",
    "backspace": "Backspace",
    "delete": "Del",
    "insert": "Ins",
    "home": "Home",
    "end": "End",
    "up": "↑",
    "down": "↓",
    "left": "←",
    "right": "→",
    "pageup": "PgUp",
    "pagedown": "PgDn",
    "space": "Space",
    "ctrl+space": "Ctrl+Space",
}


HEADER_HINT_PRIORITY = {
    # Lower numbers are more important and survive narrower terminals.
    "quit": 1,
    "toggle_pane": 2,
    "edit": 3,
    "search": 4,
    "toggle_mouse": 5,
    "reset_outline": 6,
    "expand_all": 7,
    "collapse_all": 8,
}


def display_key_name(token: str) -> str:
    token = normalize_key_name(token) or ""
    if token.startswith("ctrl+") and len(token) == 6:
        return "Ctrl+" + token[-1].upper()
    if token in _KEY_LABELS:
        return _KEY_LABELS[token]
    if re.fullmatch(r"f(?:[1-9]|1[0-2])", token):
        return token.upper()
    if len(token) == 1 and token.isalpha():
        # Display letter shortcuts in the same capitalized style as named
        # keys; key_token() still matches the original lowercase input.
        return token.upper()
    return token

# Some Python curses builds (notably macOS) expose button 4 but omit button 5.
# ncurses keeps a fixed ABI for these bits, so the fallbacks use the real
# ncurses values (BUTTON4_PRESSED = 1 << 16, BUTTON5_PRESSED = 1 << 21) even
# when a build does not export the constant names.  Guessing other bit
# positions silently disables wheel scrolling in that direction.
MOUSE_WHEEL_UP = getattr(curses, "BUTTON4_PRESSED", 1 << 16) | getattr(
    curses, "BUTTON4_CLICKED", 0
)
MOUSE_WHEEL_DOWN = getattr(curses, "BUTTON5_PRESSED", 1 << 21) | getattr(
    curses, "BUTTON5_CLICKED", 0
)
BUTTON1_PRESSED = getattr(curses, "BUTTON1_PRESSED", 0)
BUTTON1_RELEASED = getattr(curses, "BUTTON1_RELEASED", 0)
MOUSE_CLICKED_EVENTS = (
    getattr(curses, "BUTTON1_CLICKED", 0)
    | getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
    | getattr(curses, "BUTTON1_TRIPLE_CLICKED", 0)
)
MOUSE_CLICK = (
    BUTTON1_PRESSED
    | BUTTON1_RELEASED
    | getattr(curses, "BUTTON1_CLICKED", 0)
    | getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
    | getattr(curses, "BUTTON1_TRIPLE_CLICKED", 0)
)

# Explicit DECSET enable/disable.  Some remote terminfo entries (notably the
# system ncurses on macOS) lack mouse support, and some terminals ignore the
# combined "?1006;1000h" that ncurses emits.  Sending the two modes separately
# makes the terminal report the mouse over SSH; the raw ESC fallback can decode
# the events even when the remote curses cannot.
MOUSE_ENABLE_SEQUENCE = b"\x1b[?1006h\x1b[?1000h"
MOUSE_DISABLE_SEQUENCE = b"\x1b[?1006l\x1b[?1000l"

# Some terminals (and tmux configurations) send the SGR extended mouse
# protocol.  Curses does not always decode it, so a leading ESC would otherwise
# be mistaken for the user pressing Esc and quit the UI.
SGR_MOUSE_RE = re.compile(r"^\[<(\d+);(\d+);(\d+)([Mm])$")
SGR_MOUSE_FIND_RE = re.compile(r"\[<(\d+);(\d+);(\d+)([Mm])")
# urxvt 1015 mouse protocol: ESC [ button ; x ; y M
EXT_MOUSE_RE = re.compile(r"^\[(\d+);(\d+);(\d+)M$")
EXT_MOUSE_FIND_RE = re.compile(r"\[(\d+);(\d+);(\d+)M")


def editor_argv() -> List[str]:
    """Return the configured editor command, defaulting to vim."""
    raw = os.environ.get("EDITOR", "")
    try:
        parts = shlex.split(raw) if raw.strip() else []
    except ValueError:
        parts = []
    return parts or ["vim"]


# Editors that accept the vim-style "+LINE file" argument.  Match by basename
# so paths such as /usr/bin/vim or /opt/homebrew/bin/nvim work too.
VIM_EDITOR_NAMES = {
    "gvim",
    "gview",
    "mvim",
    "nvim",
    "rgvim",
    "rgview",
    "vi",
    "view",
    "vim",
}


def editor_supports_line(program: str) -> bool:
    name = os.path.basename(program).lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return name in VIM_EDITOR_NAMES


def editor_argv_for(path: str, line: Optional[int] = None) -> List[str]:
    """Build an editor command, adding a line argument for Vim-family editors."""
    argv = editor_argv()
    if line is not None and editor_supports_line(argv[0]):
        argv.append("+{0}".format(max(1, int(line))))
    argv.append(path)
    return argv


@dataclass
class Layout:
    height: int
    width: int
    left_x: int
    left_w: int
    right_x: int
    right_w: int
    top: int
    box_h: int
    inner_top: int
    inner_bottom: int
    inner_rows: int


@dataclass
class SearchResult:
    text: str
    location: str = ""
    node_id: Optional[str] = None
    command_id: Optional[str] = None
    line_index: int = -1
    spans: Optional[List[Span]] = None


@dataclass
class SearchSnapshot:
    cursor_id: Optional[str]
    expanded: Set[str]
    pane: str
    command: Optional[str]
    scroll: int
    left_offset: int
    notice: str


@dataclass
class EditSnapshot:
    cursor_id: Optional[str]
    expanded: Set[str]
    pane: str
    command: Optional[str]
    scroll: int
    left_offset: int
    content_node_id: Optional[str]
    content_detached: bool


class Tui:
    def __init__(
        self,
        root: Node,
        state_path,
        md_hash: str,
        reload_documents: Optional[Callable[[], Tuple[Node, str]]] = None,
        config: Optional[AppConfig] = None,
    ):
        self.root = root
        self.state_path = state_path
        self.md_hash = md_hash
        self.reload_documents = reload_documents
        self.config = config or default_config()
        self.language = normalize_language(self.config.language)
        self.style = self.config.style
        self.keys = self.config.keys

        saved = load_state(state_path, root, md_hash)
        self.expanded = saved.expanded
        self.cursor_id = saved.cursor
        self.pane = saved.pane
        self.selected_command_id = saved.command
        self.scroll_offset = saved.scroll
        self.left_offset = saved.left_offset

        self.mode = "nav"
        self.search_scope = ""
        self.search_query = ""
        self.search_results: List[SearchResult] = []
        self.search_result_index = 0
        self.search_offset = 0
        self.search_snapshot: Optional[SearchSnapshot] = None
        self.notice = ""
        self.quit = False
        self.stdscr = None
        self.mouse_enabled = True
        self._pending_mouse_click: Optional[Tuple[int, int]] = None
        self._last_click_at: Optional[float] = None
        self._last_click_x = -1
        self._last_click_y = -1

        self.content_node_id: Optional[str] = None
        self.content_lines: List[ContentLine] = []
        self.command_ids: List[str] = []
        self.content_width = -1
        self._content_detached = False
        self._debug_file = None
        debug_path = os.environ.get("PLAKTA_DEBUG_INPUT") or os.environ.get(
            "HELPME_DEBUG_INPUT"
        )
        if debug_path:
            try:
                self._debug_file = open(debug_path, "a", encoding="utf-8")
            except OSError:
                self._debug_file = None

        # Fallbacks for terminals without colors.
        self.selected_attr = curses.A_REVERSE
        self.selected_accent_attr = curses.A_REVERSE | curses.A_BOLD
        self.accent_attr = curses.A_BOLD
        self.focus_border_attr = curses.A_BOLD
        self.border_attr = curses.A_DIM
        self.inline_attr = curses.A_DIM
        bold_command = curses.A_BOLD if self.style.preview.command_bold else 0
        self.command_attr = self.accent_attr | bold_command
        self.selected_command_attr = self.selected_accent_attr | bold_command

        self._ensure_valid_cursor()
        # Pretend the saved cursor already owns the (not yet built) content so
        # the first _ensure_content() preserves the saved command and scroll
        # instead of treating this as a category change.
        self.content_node_id = self.cursor_id

    # ---------------------------------------------------------------- lifecycle

    def _t(self, key: str, **values) -> str:
        return translate(self.language, key, **values)

    def _hint_spans_from_template(
        self,
        template: str,
        bold_fields: Set[str],
        normal_fields: Optional[Set[str]] = None,
        **values,
    ) -> List[Span]:
        normal_fields = normal_fields or set()
        spans: List[Span] = []
        position = 0
        for match in re.finditer(r"\{(\w+)\}", template):
            literal = template[position : match.start()]
            if literal:
                spans.append(Span(literal, "muted"))
            name = match.group(1)
            text = str(values.get(name, match.group(0)))
            if name in normal_fields:
                style = "text"
            elif name in bold_fields:
                style = "bold"
            else:
                style = "muted"
            spans.append(Span(text, style))
            position = match.end()
        tail = template[position:]
        if tail:
            spans.append(Span(tail, "muted"))
        return spans

    def _hint_spans(
        self,
        key: str,
        bold_fields: Set[str],
        normal_fields: Optional[Set[str]] = None,
        **values,
    ) -> List[Span]:
        """Render a hint template with bold shortcuts and dim descriptions.

        ``normal_fields`` keeps selected values in the normal body text style;
        it is used for footer position information.
        """
        return self._hint_spans_from_template(
            translation_template(self.language, key),
            bold_fields,
            normal_fields,
            **values,
        )

    def _redirect_tty(self):
        """Point stdin/stdout at /dev/tty while curses is active.

        A caller (for example the Ctrl+G widget) may run plakta with stdout as
        a command-substitution pipe.  Curses must draw on the real terminal,
        then restore stdout so only the selected command is printed.  stderr is
        left alone for diagnostics.
        """
        try:
            tty_fd = os.open("/dev/tty", os.O_RDWR)
        except OSError:
            return None
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            saved = (os.dup(0), os.dup(1))
            os.dup2(tty_fd, 0)
            os.dup2(tty_fd, 1)
            return saved
        except OSError:
            return None
        finally:
            os.close(tty_fd)

    def _restore_tty(self, saved) -> None:
        if not saved:
            return
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved[0], 0)
            os.dup2(saved[1], 1)
        finally:
            for fd in saved:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def run(self) -> Optional[str]:
        locale.setlocale(locale.LC_ALL, "")
        saved_fds = self._redirect_tty()
        try:
            self.stdscr = curses.initscr()
            try:
                curses.noecho()
                curses.raw()
                self.stdscr.keypad(True)
                try:
                    curses.curs_set(0)
                except curses.error:
                    pass
                try:
                    curses.set_escdelay(25)
                except (AttributeError, curses.error):
                    pass
                self._init_colors()
                self._apply_mouse()
                self._debug_log(
                    "env",
                    {
                        "TERM": os.environ.get("TERM"),
                        "curses": curses.version,
                        "all_mouse_events": getattr(
                            curses, "ALL_MOUSE_EVENTS", None
                        ),
                        "wheel_up": MOUSE_WHEEL_UP,
                        "wheel_down": MOUSE_WHEEL_DOWN,
                    },
                )
                while True:
                    self.draw()
                    try:
                        key = self.stdscr.get_wch()
                        self._debug_log("key", repr(key))
                    except KeyboardInterrupt:
                        self._save()
                        self.quit = True
                        return None
                    except curses.error:
                        continue
                    result = self.handle(key)
                    if result is not None:
                        return result
                    if self.quit:
                        return None
            finally:
                self._close()
        finally:
            self._restore_tty(saved_fds)

    def _close(self) -> None:
        try:
            curses.mousemask(0)
        except curses.error:
            pass
        try:
            curses.noraw()
            curses.echo()
        except curses.error:
            pass
        try:
            curses.endwin()
        except curses.error:
            pass
        if self._debug_file is not None:
            try:
                self._debug_file.close()
            except OSError:
                pass
            self._debug_file = None

    def _init_colors(self) -> None:
        if not curses.has_colors():
            return
        try:
            curses.start_color()
            curses.use_default_colors()
        except curses.error:
            return
        colors = getattr(curses, "COLORS", 0)
        accent = resolve_curses_color(self.style.accent_color, colors)
        default_fg = resolve_curses_color(self.style.default_fg, colors)
        default_bg = resolve_curses_color(self.style.default_bg, colors)
        selected_fg = resolve_curses_color(self.style.selected_fg, colors)
        selected_bg = resolve_curses_color(self.style.selected_bg, colors)
        inline_fg = resolve_curses_color(
            self.style.preview.inline_code_fg, colors
        )
        try:
            # Make the configured foreground/background the pair-0 defaults so
            # ordinary text and empty rows inherit them without per-span pairs.
            curses.assume_default_colors(default_fg, default_bg)
        except (AttributeError, curses.error):
            pass
        try:
            curses.init_pair(1, selected_fg, selected_bg)  # selected text
            curses.init_pair(2, accent, selected_bg)       # accent on selection
            curses.init_pair(3, accent, default_bg)        # accent on body
            curses.init_pair(4, inline_fg, default_bg)     # inline code
            self.selected_attr = curses.color_pair(1)
            self.selected_accent_attr = curses.color_pair(2)
            self.accent_attr = curses.color_pair(3)
            self.inline_attr = curses.color_pair(4)
            bold_command = (
                curses.A_BOLD if self.style.preview.command_bold else 0
            )
            self.command_attr = self.accent_attr | bold_command
            self.selected_command_attr = (
                self.selected_accent_attr | bold_command
            )
            self.focus_border_attr = curses.color_pair(3) | curses.A_BOLD
            self.border_attr = curses.A_DIM
            return
        except curses.error:
            pass
        try:
            curses.init_pair(1, curses.COLOR_YELLOW, -1)
            self.accent_attr = curses.color_pair(1)
            self.focus_border_attr = curses.color_pair(1) | curses.A_BOLD
            self.selected_attr = curses.A_REVERSE
            self.selected_accent_attr = curses.A_REVERSE | curses.A_BOLD
            self.border_attr = curses.A_DIM
        except curses.error:
            pass

    def _apply_mouse(self) -> None:
        if self.mouse_enabled:
            try:
                curses.mousemask(curses.ALL_MOUSE_EVENTS)
            except (curses.error, AttributeError):
                pass
            try:
                curses.mouseinterval(200)
            except (curses.error, AttributeError):
                pass
            self._write_tty(MOUSE_ENABLE_SEQUENCE)
        else:
            try:
                curses.mousemask(0)
            except (curses.error, AttributeError):
                pass
            try:
                curses.flushinp()
            except curses.error:
                pass
            self._write_tty(MOUSE_DISABLE_SEQUENCE)

    def _write_tty(self, data: bytes) -> None:
        """Write a control sequence straight to the terminal, never stdout.

        stdout may be a command-substitution pipe (Ctrl+G widget).  Opening
        /dev/tty keeps mouse-mode sequences out of the captured command.
        """
        try:
            fd = os.open("/dev/tty", os.O_WRONLY)
        except OSError:
            return
        try:
            os.write(fd, data)
        except OSError:
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass

    # ---------------------------------------------------------------- geometry

    def _screen_size(self) -> Tuple[int, int]:
        if self.stdscr is not None:
            return self.stdscr.getmaxyx()
        return 24, 80

    def _layout(self) -> Layout:
        height, width = self._screen_size()
        top = 1
        box_h = max(3, height - 2)

        left_w = max(
            self.style.outline.min_width,
            int(width * self.style.outline.ratio),
        )
        if width - left_w - 1 < 18:
            left_w = max(self.style.outline.min_width, width // 3)
        left_w = max(12, min(left_w, width - 21))
        right_x = left_w + 1
        right_w = max(10, width - right_x)

        inner_top = top + 1
        inner_bottom = top + box_h - 2
        inner_rows = max(1, inner_bottom - inner_top + 1)
        return Layout(
            height=height,
            width=width,
            left_x=0,
            left_w=left_w,
            right_x=right_x,
            right_w=right_w,
            top=top,
            box_h=box_h,
            inner_top=inner_top,
            inner_bottom=inner_bottom,
            inner_rows=inner_rows,
        )

    # ---------------------------------------------------------------- drawing

    def _safe(
        self, y: int, x: int, text: str, attr: int = 0, max_cells: Optional[int] = None
    ) -> None:
        height, width = self._screen_size()
        if y < 0 or y >= height or x < 0 or x >= width or not text:
            return
        available = width - x
        if max_cells is not None:
            available = min(available, max_cells)
        clipped = truncate_cells(text, available)
        if not clipped:
            return
        try:
            self.stdscr.addstr(y, x, clipped, attr)
        except curses.error:
            pass

    def _fill(self, y: int, x: int, width: int, attr: int = 0) -> None:
        if width <= 0:
            return
        try:
            self.stdscr.addstr(y, x, " " * width, attr)
        except curses.error:
            self._safe(y, x, " " * width, attr)

    def _style_attr(self, style: str, selected: bool = False) -> int:
        if selected:
            if style == "accent":
                return self.selected_accent_attr
            if style in ("command", "command_inline"):
                return self.selected_command_attr
            if style in ("inline", "code"):
                return self.selected_attr
            if style in ("muted", "strike"):
                return self.selected_attr | curses.A_DIM
            if style == "link":
                return self.selected_attr | curses.A_UNDERLINE
            if style in ("bold", "heading", "group", "italic"):
                return self.selected_attr | curses.A_BOLD
            return self.selected_attr
        if style == "accent":
            return self.accent_attr
        if style in ("command", "command_inline"):
            return self.command_attr
        if style in ("inline", "code"):
            return self.inline_attr
        if style in ("muted", "strike"):
            return curses.A_DIM
        if style == "link":
            return curses.A_UNDERLINE
        if style in ("bold", "heading", "group", "italic"):
            return curses.A_BOLD
        return curses.A_NORMAL

    def _draw_spans(
        self,
        y: int,
        x: int,
        width: int,
        spans: List[Span],
        selected: bool = False,
    ) -> None:
        used = 0
        for span in spans:
            if used >= width:
                break
            remaining = width - used
            clipped = truncate_cells(span.text, remaining)
            if not clipped:
                continue
            self._safe(
                y,
                x + used,
                clipped,
                self._style_attr(span.style, selected),
                remaining,
            )
            used += text_cells(clipped)

    def _draw_pane_row(
        self, y: int, x: int, width: int, text: str, selected: bool
    ) -> None:
        if width <= 0:
            return
        self._fill(y, x, width, self.selected_attr if selected else 0)
        if selected:
            self._safe(y, x, self.style.selection_marker, self.selected_accent_attr, 1)
            self._safe(y, x + 1, text, self.selected_attr, width - 1)
        else:
            self._safe(y, x + 1, text, 0, width - 1)

    def _draw_full_row(self, y: int, width: int, text: str, selected: bool) -> None:
        self._fill(y, 0, width, self.selected_attr if selected else 0)
        if selected:
            self._safe(y, 0, self.style.selection_marker, self.selected_accent_attr, 1)
            self._safe(y, 1, text, self.selected_attr, width - 1)
        else:
            self._safe(y, 0, text, 0, max(1, width - 1))

    def _draw_box(
        self,
        layout: Layout,
        left: int,
        width: int,
        title: str,
        focused: bool,
    ) -> None:
        attr = self.focus_border_attr if focused else self.border_attr
        top = layout.top
        height = layout.box_h
        self._safe(top, left, "┌" + "─" * (width - 2) + "┐", attr)
        for row in range(top + 1, top + height - 1):
            self._safe(row, left, "│", attr)
            self._safe(row, left + width - 1, "│", attr)
        self._safe(top + height - 1, left, "└" + "─" * (width - 2) + "┘", attr)

        marker = (
            (self.style.focus_marker or "●") + " "
            if focused
            else (self.style.unfocused_marker or "○") + " "
        )
        label = truncate_cells(marker + title, max(0, width - 5))
        if label:
            label_attr = self.focus_border_attr if focused else self.border_attr
            self._safe(top, left + 2, " " + label + " ", label_attr, width - 3)

    def _header_hint_values(self) -> Dict[str, str]:
        return {
            "toggle_pane": display_key_name(self.keys.key("toggle_pane")),
            "edit": display_key_name(self.keys.key("edit")),
            "search": display_key_name(self.keys.key("search")),
            "reset_outline": display_key_name(self.keys.key("reset_outline")),
            "expand_all": display_key_name(self.keys.key("expand_all")),
            "collapse_all": display_key_name(self.keys.key("collapse_all")),
            "toggle_mouse": display_key_name(self.keys.key("toggle_mouse")),
            "quit": display_key_name(self.keys.key("quit")),
        }

    def _header_hint_items(
        self,
    ) -> List[Tuple[str, List[Span], int, int]]:
        """Split the translated header into independently collapsible items."""
        template = translation_template(self.language, "header_hint")
        values = self._header_hint_values()
        bold_fields = set(values)
        items: List[Tuple[str, List[Span], int, int]] = []
        for chunk in re.split(r" {2,}", template.strip()):
            match = re.search(r"\{(\w+)\}", chunk)
            if match is None:
                continue
            field = match.group(1)
            spans = self._hint_spans_from_template(
                chunk, bold_fields, **values
            )
            text = "".join(span.text for span in spans)
            items.append(
                (
                    field,
                    spans,
                    text_cells(text),
                    HEADER_HINT_PRIORITY.get(field, 100),
                )
            )
        return items

    def _compose_header_hint(
        self,
        items: List[Tuple[str, List[Span], int, int]],
        visible: Set[int],
        show_ellipsis: bool,
    ) -> List[Span]:
        spans: List[Span] = []
        index = 0
        while index < len(items):
            if index in visible:
                if spans:
                    spans.append(Span("  ", "muted"))
                spans.extend(items[index][1])
                index += 1
                continue
            while index < len(items) and index not in visible:
                index += 1
            if show_ellipsis:
                if spans:
                    spans.append(Span("  ", "muted"))
                spans.append(Span("…", "muted"))
        return spans

    def _header_hint_width(
        self,
        items: List[Tuple[str, List[Span], int, int]],
        visible: Set[int],
        show_ellipsis: bool,
    ) -> int:
        return text_cells(
            "".join(
                span.text
                for span in self._compose_header_hint(
                    items, visible, show_ellipsis
                )
            )
        )

    def _header_hint_spans(
        self, max_width: Optional[int] = None
    ) -> List[Span]:
        items = self._header_hint_items()
        if not items:
            return []
        visible = set(range(len(items)))
        if max_width is None:
            return self._compose_header_hint(items, visible, False)

        def fits(show_ellipsis: bool) -> bool:
            return (
                self._header_hint_width(items, visible, show_ellipsis)
                <= max_width
            )

        # Fit without the optional ellipsis first, so the marker itself never
        # causes a higher-priority shortcut to be hidden.
        while len(visible) > 1 and not fits(False):
            lowest = max(
                visible, key=lambda item_index: items[item_index][3]
            )
            visible.remove(lowest)

        hidden = len(visible) < len(items)
        return self._compose_header_hint(
            items, visible, hidden and fits(True)
        )

    def draw(self) -> None:
        self.stdscr.erase()
        height, width = self._screen_size()
        if height < 7 or width < 40:
            self._safe(0, 0, self._t("terminal_too_small"), curses.A_BOLD)
            self.stdscr.refresh()
            return

        if self.mode == "search":
            self._draw_search_view(height, width)
            self._draw_signature(height, width)
            self.stdscr.refresh()
            return

        layout = self._layout()
        self._ensure_content(layout)

        self._draw_spans(
            0, 0, width - 1, self._header_hint_spans(width - 1), False
        )

        visible = self._visible()
        left_title = self._t("outline")
        if visible:
            left_title = self._t(
                "outline_count",
                index=self._left_index() + 1,
                total=len(visible),
            )
        node = self._content_node()
        right_title = (
            node.breadcrumb if node is not None else self._t("content")
        )

        self._draw_box(
            layout, layout.left_x, layout.left_w, left_title, self.pane == "left"
        )
        self._draw_box(
            layout, layout.right_x, layout.right_w, right_title, self.pane == "right"
        )
        self._draw_left(layout)
        self._draw_right(layout)
        self._draw_footer(layout)
        self._draw_signature(height, width)
        self.stdscr.refresh()

    def _draw_left(self, layout: Layout) -> None:
        visible = self._visible()
        self._clamp_left_offset(visible)
        rows = layout.inner_rows
        x = layout.left_x + 1
        width = layout.left_w - 2
        for row in range(rows):
            index = self.left_offset + row
            y = layout.inner_top + row
            if index >= len(visible):
                self._fill(y, x, width, 0)
                continue
            node, depth = visible[index]
            text = "  " * depth + self._nav_icon(node) + " " + node.title
            self._draw_pane_row(
                y, x, width, text, index == self._left_index()
            )

    def _draw_right(self, layout: Layout) -> None:
        self._ensure_content(layout)
        self._clamp_scroll(layout)
        rows = layout.inner_rows
        x = layout.right_x + 1
        width = layout.right_w - 2
        for row in range(rows):
            y = layout.inner_top + row
            index = self.scroll_offset + row
            if index >= len(self.content_lines):
                self._fill(y, x, width, 0)
                continue
            line = self.content_lines[index]
            selected = (
                line.command_id is not None
                and line.command_id == self.selected_command_id
            )
            if selected:
                self._fill(y, x, width, self.selected_attr)
                self._safe(y, x, self.style.selection_marker, self.selected_accent_attr, 1)
                self._draw_spans(y, x + 1, width - 1, line.spans, True)
            else:
                self._fill(y, x, width, 0)
                self._draw_spans(y, x + 1, width - 1, line.spans, False)

        if not self.content_lines:
            self._safe(
                layout.inner_top,
                x + 1,
                self._t("content_empty"),
                curses.A_DIM,
                width,
            )

    def _footer_text_width(self, width: int) -> int:
        """Reserve the bottom-right corner for the product signature."""
        reserved = text_cells(PRODUCT_SIGNATURE) + 2
        return max(1, width - 1 - reserved)

    def _draw_signature(self, height: int, width: int) -> None:
        cells = text_cells(PRODUCT_SIGNATURE)
        x = width - 1 - cells
        if height <= 0 or x <= 0:
            return
        self._safe(height - 1, x, PRODUCT_SIGNATURE, curses.A_DIM, cells)

    def _draw_footer(self, layout: Layout) -> None:
        height, width = self._screen_size()
        footer_width = self._footer_text_width(width)
        if self.notice:
            self._safe(height - 1, 0, self.notice, self.accent_attr, footer_width)
            return

        visible = self._visible()
        left_total = len(visible)
        left_index = self._left_index() + 1 if left_total else 0
        command_total = len(self.command_ids)
        command_index = self._command_index() + 1 if command_total else 0

        if self.pane == "left":
            spans = self._hint_spans(
                "footer_left",
                {"enter", "left", "right", "toggle_pane"},
                {"position"},
                position=self._t(
                    "outline_count", index=left_index, total=left_total
                ),
                enter=display_key_name(self.keys.key("enter")),
                left=display_key_name(self.keys.key("left")),
                right=display_key_name(self.keys.key("right")),
                toggle_pane=display_key_name(self.keys.key("toggle_pane")),
            )
        elif command_total:
            spans = self._hint_spans(
                "footer_commands",
                {
                    "enter",
                    "left",
                    "toggle_pane",
                    "up",
                    "down",
                    "page_up",
                    "page_down",
                },
                {"position"},
                position=self._t(
                    "command_count", index=command_index, total=command_total
                ),
                enter=display_key_name(self.keys.key("enter")),
                left=display_key_name(self.keys.key("left")),
                toggle_pane=display_key_name(self.keys.key("toggle_pane")),
                up=display_key_name(self.keys.key("up")),
                down=display_key_name(self.keys.key("down")),
                page_up=display_key_name(self.keys.key("page_up")),
                page_down=display_key_name(self.keys.key("page_down")),
            )
        else:
            spans = self._hint_spans(
                "footer_no_commands",
                {"left", "toggle_pane", "page_up", "page_down"},
                left=display_key_name(self.keys.key("left")),
                toggle_pane=display_key_name(self.keys.key("toggle_pane")),
                page_up=display_key_name(self.keys.key("page_up")),
                page_down=display_key_name(self.keys.key("page_down")),
            )
        if not self.mouse_enabled:
            spans.append(Span(self._t("mouse_off_suffix"), "muted"))
        self._draw_spans(height - 1, 0, footer_width, spans, False)

    def _draw_search_view(self, height: int, width: int) -> None:
        layout = self._layout()
        previous_content_width = self.content_width
        self._ensure_content(layout)
        if (
            self.search_scope == "page"
            and self.search_query
            and self.content_width != previous_content_width
        ):
            # A resize rebuilt the wrapped lines; remap page results to them.
            self._update_search_results()

        self._draw_spans(
            0, 0, width - 1, self._header_hint_spans(width - 1), False
        )

        visible = self._visible()
        left_title = self._t("outline")
        if visible:
            left_title = self._t(
                "outline_count",
                index=self._left_index() + 1,
                total=len(visible),
            )
        node = self._content_node()
        right_title = (
            node.breadcrumb if node is not None else self._t("content")
        )

        total = len(self.search_results)
        index = self.search_result_index + 1 if total else 0
        if self.search_scope == "dir":
            left_title = self._t(
                "search_outline_title", index=index, total=total
            )
        else:
            right_title = self._t(
                "search_page_title", index=index, total=total
            )

        self._draw_box(
            layout, layout.left_x, layout.left_w, left_title, self.pane == "left"
        )
        self._draw_box(
            layout, layout.right_x, layout.right_w, right_title, self.pane == "right"
        )

        if self.search_scope == "dir":
            self._draw_search_results(layout, "left")
            self._draw_right(layout)
        else:
            self._draw_left(layout)
            self._draw_search_results(layout, "right")
        self._draw_search_bar(height, width)

    def _draw_search_results(self, layout: Layout, area: str) -> None:
        if area == "left":
            x = layout.left_x + 1
            width = layout.left_w - 2
        else:
            x = layout.right_x + 1
            width = layout.right_w - 2

        rows = layout.inner_rows
        self._clamp_search_offset(rows)
        for row in range(rows):
            y = layout.inner_top + row
            index = self.search_offset + row
            if index >= len(self.search_results):
                self._fill(y, x, width, 0)
                continue
            result = self.search_results[index]
            selected = index == self.search_result_index
            if selected:
                self._fill(y, x, width, self.selected_attr)
                self._safe(y, x, self.style.selection_marker, self.selected_accent_attr, 1)
                self._draw_spans(
                    y,
                    x + 1,
                    width - 1,
                    self._search_result_spans(result, width - 1),
                    True,
                )
            else:
                self._fill(y, x, width, 0)
                self._draw_spans(
                    y,
                    x + 1,
                    width - 1,
                    self._search_result_spans(result, width - 1),
                    False,
                )

        if not self.search_results:
            message = (
                self._t("search_empty")
                if not self.search_query.strip()
                else self._t("search_no_match")
            )
            self._fill(layout.inner_top, x, width, 0)
            self._safe(layout.inner_top, x + 1, message, curses.A_DIM, width - 1)

    def _search_result_spans(
        self, result: SearchResult, width: Optional[int] = None
    ) -> List[Span]:
        if self.search_scope == "dir":
            text = result.text
            if width is not None and text_cells(text) > width - 2:
                # Heading search matches the title, which is the tail of the
                # breadcrumb; keep the tail so the match stays visible.
                text = tail_truncate_cells(text, width - 2)
            spans = [
                Span((self.style.search_marker or "▸") + " ", "accent")
            ]
            spans += self._highlight_text(
                text, self.search_query, "text", "accent"
            )
            return spans

        spans: List[Span] = []
        used = 0
        if result.location:
            location = result.location
            if width is not None:
                max_location = max(8, width // 3)
                if text_cells(location) > max_location:
                    location = (
                        truncate_cells(location, max_location - 1) + "…"
                    )
            spans.append(Span(location + "  ", "muted"))
            used = text_cells(location) + 2

        snippet_width = max(8, (width or 80) - used)
        if (
            result.spans is not None
            and text_cells(result.text) <= snippet_width
        ):
            spans += self._highlight_spans(result.spans, self.search_query)
        else:
            snippet = self._make_snippet(
                result.text, self.search_query, snippet_width
            )
            spans += self._highlight_text(
                snippet, self.search_query, "text", "accent"
            )
        return spans

    def _make_snippet(self, text: str, query: str, max_cells: int) -> str:
        if not query:
            return truncate_cells(text, max_cells)
        position = text.lower().find(query.lower())
        if position < 0:
            return truncate_cells(text, max_cells)
        context = max(2, max_cells // 6)
        start = max(0, position - context)
        end = min(len(text), start + max(4, max_cells))
        snippet = text[start:end]
        if start > 0:
            snippet = "…" + snippet
        if end < len(text):
            snippet += "…"
        return snippet

    def _highlight_text(
        self,
        text: str,
        query: str,
        base_style: str = "text",
        match_style: str = "accent",
    ) -> List[Span]:
        if not query:
            return [Span(text, base_style)]
        lower = text.lower()
        needle = query.lower()
        if not needle:
            return [Span(text, base_style)]
        spans: List[Span] = []
        start = 0
        while True:
            position = lower.find(needle, start)
            if position < 0:
                break
            if position > start:
                spans.append(Span(text[start:position], base_style))
            spans.append(
                Span(text[position : position + len(needle)], match_style)
            )
            start = position + len(needle)
        if start < len(text):
            spans.append(Span(text[start:], base_style))
        return spans or [Span(text, base_style)]

    def _highlight_spans(
        self, spans: List[Span], query: str
    ) -> List[Span]:
        if not query:
            return list(spans)
        chars = _spans_to_chars(spans)
        text = "".join(char for char, _style in chars)
        lower = text.lower()
        needle = query.lower()
        if not needle:
            return list(spans)

        ranges: List[Tuple[int, int]] = []
        start = 0
        while True:
            position = lower.find(needle, start)
            if position < 0:
                break
            ranges.append((position, position + len(needle)))
            start = position + len(needle)
        if not ranges:
            return list(spans)

        mask = [False] * len(chars)
        for begin, end in ranges:
            for index in range(begin, min(end, len(mask))):
                mask[index] = True
        return _chars_to_spans(
            [
                (char, "accent" if mask[index] else style)
                for index, (char, style) in enumerate(chars)
            ]
        )

    def _draw_search_bar(self, height: int, width: int) -> None:
        scope = (
            self._t("search_scope_outline")
            if self.search_scope == "dir"
            else self._t("search_scope_page")
        )
        total = len(self.search_results)
        index = self.search_result_index + 1 if total else 0
        spans = [
            Span(scope + ": ", "accent"),
            Span(self.search_query + "▏", "bold"),
        ]
        if not self.search_query.strip():
            spans.append(Span(self._t("search_placeholder"), "muted"))
        spans.append(Span("  [{0}/{1}]".format(index, total), "muted"))
        spans.extend(
            self._hint_spans(
                "search_hints",
                {"select", "jump", "cancel"},
                select="↑↓",
                jump=display_key_name(self.keys.key("enter")),
                cancel="Esc",
            )
        )
        self._fill(height - 1, 0, width, 0)
        self._draw_spans(
            height - 1, 0, self._footer_text_width(width), spans, False
        )

    # ---------------------------------------------------------------- helpers

    def _visible(self) -> List[Tuple[Node, int]]:
        return visible_nav_nodes(self.root, self.expanded)

    def _left_index(self) -> int:
        visible = self._visible()
        for index, (node, _depth) in enumerate(visible):
            if node.id == self.cursor_id:
                return index
        return 0

    def _selected_node(self) -> Optional[Node]:
        node = find_node(self.root, self.cursor_id)
        if node is not None and node.kind in HEADING_KINDS:
            return node
        visible = self._visible()
        return visible[0][0] if visible else None

    def _content_node(self) -> Optional[Node]:
        """Node whose Markdown is currently displayed in the right pane."""
        node = find_node(self.root, self.content_node_id)
        if node is not None and node.kind in HEADING_KINDS:
            return node
        return self._selected_node()

    def _ensure_valid_cursor(self) -> None:
        visible = self._visible()
        visible_ids = {node.id for node, _depth in visible}
        if self.cursor_id not in visible_ids:
            self.cursor_id = visible[0][0].id if visible else None
        if self.pane not in ("left", "right"):
            self.pane = "left"

    def _clamp_left_offset(self, visible: Optional[List[Tuple[Node, int]]] = None) -> None:
        if visible is None:
            visible = self._visible()
        rows = self._layout().inner_rows
        maximum = max(0, len(visible) - rows)
        self.left_offset = max(0, min(self.left_offset, maximum))

    def _ensure_left_visible(
        self, visible: Optional[List[Tuple[Node, int]]] = None
    ) -> None:
        if visible is None:
            visible = self._visible()
        if not visible:
            self.left_offset = 0
            return
        rows = self._layout().inner_rows
        index = self._left_index()
        if index < self.left_offset:
            self.left_offset = index
        elif index >= self.left_offset + rows:
            self.left_offset = index - rows + 1
        self._clamp_left_offset(visible)

    def _max_scroll(self, layout: Optional[Layout] = None) -> int:
        layout = layout or self._layout()
        return max(0, len(self.content_lines) - layout.inner_rows)

    def _clamp_scroll(self, layout: Optional[Layout] = None) -> None:
        self.scroll_offset = max(0, min(self.scroll_offset, self._max_scroll(layout)))

    def _command_index(self) -> int:
        try:
            return self.command_ids.index(self.selected_command_id)  # type: ignore[arg-type]
        except (ValueError, TypeError):
            return -1

    def _ensure_selected_visible(self) -> None:
        if not self.selected_command_id:
            return
        indices = [
            index
            for index, line in enumerate(self.content_lines)
            if line.command_id == self.selected_command_id
        ]
        if not indices:
            return
        rows = self._layout().inner_rows
        start = indices[0]
        end = indices[-1]
        if start < self.scroll_offset:
            self.scroll_offset = start
        elif end >= self.scroll_offset + rows:
            self.scroll_offset = end - rows + 1
        self._clamp_scroll()

    def _ensure_content(self, layout: Optional[Layout] = None) -> None:
        layout = layout or self._layout()
        width = max(10, layout.right_w - 3)
        node = (
            self._content_node()
            if self._content_detached
            else self._selected_node()
        )
        node_id = node.id if node is not None else None

        if node_id == self.content_node_id and width == self.content_width:
            if self.selected_command_id not in self.command_ids:
                self.selected_command_id = (
                    self.command_ids[0] if self.command_ids else None
                )
            return

        previous_id = self.content_node_id
        self.content_node_id = node_id
        self.content_width = width
        self.content_lines = build_content_lines(
            node, width, style=self.style, language=self.language
        )
        self.command_ids = []
        for line in self.content_lines:
            if line.command_id and line.command_id not in self.command_ids:
                self.command_ids.append(line.command_id)

        if previous_id != node_id:
            self.selected_command_id = (
                self.command_ids[0] if self.command_ids else None
            )
            self.scroll_offset = 0
        elif self.selected_command_id not in self.command_ids:
            self.selected_command_id = (
                self.command_ids[0] if self.command_ids else None
            )
        self._clamp_scroll(layout)

    def _clamp_search_offset(self, rows: Optional[int] = None) -> None:
        if rows is None:
            rows = self._layout().inner_rows
        maximum = max(0, len(self.search_results) - rows)
        self.search_offset = max(0, min(self.search_offset, maximum))

    def _ensure_search_result_visible(self) -> None:
        rows = self._layout().inner_rows
        if not self.search_results:
            self.search_offset = 0
            return
        index = self.search_result_index
        if index < self.search_offset:
            self.search_offset = index
        elif index >= self.search_offset + rows:
            self.search_offset = index - rows + 1
        self._clamp_search_offset(rows)

    def _nav_icon(self, node: Node) -> str:
        has_headings = any(
            child.kind in HEADING_KINDS for child in node.children
        )
        if has_headings:
            if node.id in self.expanded:
                return self.style.outline.expanded or "▼"
            return self.style.outline.collapsed or "▶"
        return self.style.outline.leaf or "￭"

    # ---------------------------------------------------------------- keys

    def handle(self, key) -> Optional[str]:
        token = key_token(key)
        if token != "esc" and key != curses.KEY_MOUSE:
            self._pending_mouse_click = None
            self._last_click_at = None
        if key == curses.KEY_RESIZE:
            self.content_width = -1
            return None
        if key == "\x03":  # Ctrl+C
            self._save()
            self.quit = True
            return None
        if token == "esc":
            return self._handle_escape()
        if self.mode == "search":
            return self._handle_search(key)
        if key == curses.KEY_MOUSE:
            return self._handle_mouse()
        if self._matches(token, "toggle_pane"):
            self._toggle_pane()
            return None
        if self._matches(token, "search"):
            self._start_search()
            return None
        if self._matches(token, "reset_outline"):
            self._reset_outline()
            return None
        if self._matches(token, "toggle_mouse"):
            self._toggle_mouse()
            return None
        if self._matches(token, "expand_all"):
            self._expand_all_outline()
            return None
        if self._matches(token, "collapse_all"):
            self._collapse_all_outline()
            return None
        if self._matches(token, "edit"):
            self._edit_current_document()
            return None
        if self._matches(token, "quit"):
            self._save()
            self.quit = True
            return None
        if self.pane == "left":
            return self._handle_left(key)
        return self._handle_right(key)

    def _matches(self, token: Optional[str], action: str) -> bool:
        return token is not None and token == self.keys.key(action)

    def _is_enter(self, key) -> bool:
        return self._matches(key_token(key), "enter")

    def _is_backspace(self, key) -> bool:
        return self._matches(key_token(key), "backspace")

    def _handle_left(self, key) -> Optional[str]:
        token = key_token(key)
        if self._matches(token, "up"):
            self._move_left(-1)
        elif self._matches(token, "down"):
            self._move_left(1)
        elif self._matches(token, "left"):
            self._collapse_or_parent()
        elif self._matches(token, "right"):
            self._expand_node()
        elif self._matches(token, "backspace"):
            self._back_left()
        elif self._matches(token, "enter"):
            self._toggle_pane()
        elif self._matches(token, "page_up"):
            self._page_left(-1)
        elif self._matches(token, "page_down"):
            self._page_left(1)
        elif self._matches(token, "home"):
            self._left_edge(0)
        elif self._matches(token, "end"):
            self._left_edge(-1)
        return None

    def _handle_right(self, key) -> Optional[str]:
        token = key_token(key)
        if self._matches(token, "up"):
            self._move_command(-1)
        elif self._matches(token, "down"):
            self._move_command(1)
        elif self._matches(token, "left"):
            self._toggle_pane()
        elif self._matches(token, "backspace"):
            self.pane = "left"
            self.notice = ""
            self._save()
        elif self._matches(token, "enter"):
            return self._insert_selected()
        elif self._matches(token, "page_up"):
            self._page_content(-1)
        elif self._matches(token, "page_down"):
            self._page_content(1)
        elif self._matches(token, "home"):
            self._content_edge(0)
        elif self._matches(token, "end"):
            self._content_edge(-1)
        return None

    def _handle_search(self, key) -> Optional[str]:
        token = key_token(key)
        if self._matches(token, "up"):
            self._search_move(-1)
        elif self._matches(token, "down"):
            self._search_move(1)
        elif self._matches(token, "enter"):
            self._apply_search_result()
        elif self._matches(token, "backspace"):
            if self.search_query:
                self.search_query = self.search_query[:-1]
                self._update_search_results()
        elif self._matches(token, "clear_search"):
            self.search_query = ""
            self._update_search_results()
        elif self._matches(token, "page_up"):
            rows = self._layout().inner_rows
            self.search_offset -= max(1, rows - 1)
            self._clamp_search_offset(rows)
        elif self._matches(token, "page_down"):
            rows = self._layout().inner_rows
            self.search_offset += max(1, rows - 1)
            self._clamp_search_offset(rows)
        elif self._matches(token, "home") and self.search_results:
            self.search_result_index = 0
            self._ensure_search_result_visible()
        elif self._matches(token, "end") and self.search_results:
            self.search_result_index = len(self.search_results) - 1
            self._ensure_search_result_visible()
        elif isinstance(key, str) and key.isprintable():
            self.search_query += key
            self._update_search_results()
        return None

    # ---------------------------------------------------------------- left actions

    def _select_heading(self, node: Node) -> None:
        if node is None:
            return
        was_detached = self._content_detached
        self._content_detached = False
        changed = node.id != self.cursor_id
        self.cursor_id = node.id
        if changed or was_detached:
            self.content_node_id = None
            self._ensure_content()
        self._ensure_left_visible()
        self.notice = ""

    def _move_left(self, delta: int) -> None:
        visible = self._visible()
        if not visible:
            return
        was_detached = self._content_detached
        self._content_detached = False
        index = self._left_index()
        index = max(0, min(len(visible) - 1, index + delta))
        node = visible[index][0]
        if node.id != self.cursor_id or was_detached:
            self.cursor_id = node.id
            self.content_node_id = None
            self._ensure_content()
        self._ensure_left_visible(visible)
        self.notice = ""
        self._save()

    def _left_edge(self, index: int) -> None:
        visible = self._visible()
        if not visible:
            return
        node = visible[index][0]
        self._select_heading(node)
        self._save()

    def _expand_node(self) -> None:
        """Right-arrow behavior in the outline.

        1. Collapsed and expandable -> expand, keep left focus.
        2. Already expanded -> do nothing.
        3. Not expandable -> focus the right preview pane.
        """
        node = self._selected_node()
        if node is None:
            return
        has_headings = any(
            child.kind in HEADING_KINDS for child in node.children
        )
        if has_headings:
            if node.id in self.expanded:
                return
            self.expanded.add(node.id)
            self.notice = self._t("expanded", title=node.title)
            self._save()
            return

        # Leaf heading in the outline: move focus to the preview without
        # touching its selected command or scroll offset.
        self.pane = "right"
        self.notice = ""
        self._save()

    def _toggle_outline_node(self, node: Node) -> None:
        """Double-click a heading with children to expand/collapse it."""
        has_headings = any(
            child.kind in HEADING_KINDS for child in node.children
        )
        if not has_headings:
            return
        if node.id in self.expanded:
            self.expanded.discard(node.id)
            self.notice = self._t("collapsed", title=node.title)
        else:
            self.expanded.add(node.id)
            self.notice = self._t("expanded", title=node.title)
        self._ensure_left_visible()
        self._save()

    def _collapse_or_parent(self) -> None:
        node = self._selected_node()
        if node is None:
            return
        if node.id in self.expanded:
            self.expanded.discard(node.id)
            self.notice = self._t("collapsed", title=node.title)
            self._save()
            return
        parent = heading_parent(node)
        if parent is not None:
            self._select_heading(parent)
            self.notice = self._t("returned", title=parent.title)
            self._save()
        else:
            self.notice = self._t("at_root")

    def _back_left(self) -> None:
        node = self._selected_node()
        parent = heading_parent(node)
        if parent is not None:
            self._select_heading(parent)
            self.notice = self._t("returned", title=parent.title)
            self._save()
        else:
            self.notice = self._t("at_root")

    def _page_left(self, direction: int) -> None:
        rows = self._layout().inner_rows
        self.left_offset += direction * max(1, rows - 1)
        self._clamp_left_offset()
        self.notice = ""
        self._save()

    def _keep_cursor_visible(self) -> bool:
        """Move a hidden cursor to its nearest visible heading parent."""
        visible = self._visible()
        visible_ids = {node.id for node, _depth in visible}
        if self.cursor_id in visible_ids:
            return False
        old_cursor = self.cursor_id
        node = find_node(self.root, self.cursor_id)
        while node is not None:
            if node.kind in HEADING_KINDS and node.id in visible_ids:
                self.cursor_id = node.id
                return self.cursor_id != old_cursor
            node = node.parent
        self.cursor_id = visible[0][0].id if visible else None
        return self.cursor_id != old_cursor

    def _expand_all_outline(self) -> None:
        self.expanded = {
            node.id
            for node in self.root.walk()
            if node.kind in HEADING_KINDS
            and any(child.kind in HEADING_KINDS for child in node.children)
        }
        if self._keep_cursor_visible():
            # Keep the current right-pane preview; only the outline changed.
            self._content_detached = True
        self._ensure_left_visible()
        self.notice = self._t("expanded_all")
        self._save()

    def _collapse_all_outline(self) -> None:
        self.expanded.clear()
        if self._keep_cursor_visible():
            self._content_detached = True
        self._ensure_left_visible()
        self.notice = self._t("collapsed_all")
        self._save()

    def _reset_outline(self) -> None:
        self.expanded = default_expanded(self.root)
        if self._keep_cursor_visible():
            self._content_detached = True
        self._ensure_left_visible()
        self.notice = self._t("reset_outline")
        self._save()

    # ---------------------------------------------------------------- right actions

    def _toggle_pane(self) -> None:
        self._ensure_content()
        if self.pane == "left":
            self.pane = "right"
            if not self.command_ids:
                self.notice = self._t("no_commands_scroll")
        else:
            self.pane = "left"
            self.notice = ""
        self._save()

    def _move_command(self, delta: int) -> None:
        self._ensure_content()
        if not self.command_ids:
            self.notice = self._t("no_commands")
            return
        index = self._command_index()
        if index < 0:
            index = 0
        else:
            index = max(0, min(len(self.command_ids) - 1, index + delta))
        self.selected_command_id = self.command_ids[index]
        self._ensure_selected_visible()
        self.notice = ""
        self._save()

    def _insert_selected(self) -> Optional[str]:
        self._ensure_content()
        node = (
            find_node(self.root, self.selected_command_id)
            if self.selected_command_id
            else None
        )
        if node is None or not node.command:
            self.notice = self._t("no_commands_now")
            return None
        self._save()
        return node.command

    def _page_content(self, direction: int) -> None:
        rows = self._layout().inner_rows
        self.scroll_offset += direction * max(1, rows - 1)
        self._clamp_scroll()
        self.notice = ""
        self._save()

    def _content_edge(self, offset: int) -> None:
        self.scroll_offset = 0 if offset == 0 else self._max_scroll()
        self.notice = ""
        self._save()

    # ---------------------------------------------------------------- editing

    def _suspend_ui(self) -> None:
        """Return the terminal to normal mode before an external editor runs."""
        try:
            curses.def_prog_mode()
        except (curses.error, AttributeError):
            pass
        try:
            curses.mousemask(0)
        except (curses.error, AttributeError):
            pass
        self._write_tty(MOUSE_DISABLE_SEQUENCE)
        try:
            curses.flushinp()
        except curses.error:
            pass
        try:
            curses.noraw()
            curses.echo()
        except curses.error:
            pass
        try:
            curses.endwin()
        except curses.error:
            pass

    def _resume_ui(self) -> None:
        """Re-enter curses after the editor exits, even on editor failure."""
        restored = False
        try:
            curses.reset_prog_mode()
            restored = True
        except (curses.error, AttributeError):
            pass
        if self.stdscr is None or not restored:
            try:
                self.stdscr = curses.initscr()
            except curses.error:
                return
        try:
            curses.noecho()
            curses.raw()
            self.stdscr.keypad(True)
            try:
                curses.curs_set(0)
            except curses.error:
                pass
            self._init_colors()
            self._apply_mouse()
            self.content_width = -1
            self.stdscr.clear()
            self.stdscr.refresh()
        except curses.error:
            pass

    def _snapshot_for_edit(self) -> EditSnapshot:
        self._ensure_content()
        return EditSnapshot(
            cursor_id=self.cursor_id,
            expanded=set(self.expanded),
            pane=self.pane,
            command=self.selected_command_id,
            scroll=self.scroll_offset,
            left_offset=self.left_offset,
            content_node_id=self.content_node_id,
            content_detached=self._content_detached,
        )

    def _restore_after_edit(
        self, snapshot: EditSnapshot, new_root: Node, new_hash: str
    ) -> None:
        old_root = self.root
        old_cursor = find_node(old_root, snapshot.cursor_id)
        old_content = find_node(old_root, snapshot.content_node_id)
        old_command = find_node(old_root, snapshot.command)
        old_expanded = [
            find_node(old_root, node_id) for node_id in snapshot.expanded
        ]

        new_cursor = find_node_by_locator(new_root, node_locator(old_cursor))
        if new_cursor is None:
            old_document = document_node(old_cursor)
            new_cursor = find_document_by_source(
                new_root,
                old_document.source_path if old_document is not None else None,
            )
        if new_cursor is None or new_cursor.kind not in HEADING_KINDS:
            new_cursor = next(
                (
                    node
                    for node in new_root.walk()
                    if node.kind in HEADING_KINDS
                ),
                None,
            )

        expanded: Set[str] = set()
        for old_node in old_expanded:
            if old_node is None:
                continue
            restored = find_node_by_locator(new_root, node_locator(old_node))
            if restored is not None and restored.kind in HEADING_KINDS:
                expanded.add(restored.id)

        new_command = find_node_by_locator(new_root, node_locator(old_command))
        if (
            (new_command is None or not new_command.command)
            and old_command is not None
            and old_command.command
        ):
            # A renamed entry path no longer matches; keep the same command
            # text when it still exists in the same source document.
            old_document = document_node(old_command)
            new_document = find_document_by_source(
                new_root,
                old_document.source_path if old_document is not None else None,
            )
            if new_document is not None:
                new_command = next(
                    (
                        node
                        for node in new_document.walk()
                        if node.command == old_command.command
                    ),
                    None,
                )
        if new_command is None or not new_command.command:
            new_command = None

        if snapshot.content_detached:
            new_content = find_node_by_locator(
                new_root, node_locator(old_content)
            )
            if new_content is None or new_content.kind not in HEADING_KINDS:
                new_content = new_cursor
        else:
            new_content = new_cursor

        if new_cursor is not None:
            reveal(new_cursor, expanded)

        self.root = new_root
        self.md_hash = new_hash
        self.expanded = expanded
        self.cursor_id = new_cursor.id if new_cursor is not None else None
        self.content_node_id = (
            new_content.id if new_content is not None else None
        )
        self._content_detached = snapshot.content_detached
        self.selected_command_id = (
            new_command.id if new_command is not None else None
        )
        self.pane = snapshot.pane if snapshot.pane in ("left", "right") else "left"
        self.scroll_offset = snapshot.scroll
        self.left_offset = snapshot.left_offset
        self.content_width = -1
        self._ensure_valid_cursor()
        self._ensure_content()
        self._clamp_scroll()
        self._ensure_left_visible()

    def _edit_current_document(self) -> None:
        node = self._content_node() if self.pane == "right" else self._selected_node()
        document = document_node(node)
        source_path = document.source_path if document is not None else None
        if not source_path:
            self.notice = self._t("no_document")
            return
        if self.reload_documents is None:
            self.notice = self._t("no_reload")
            return

        target_line = node.start + 1 if node is not None else None
        if self.pane == "right" and self.selected_command_id:
            command_node = find_node(self.root, self.selected_command_id)
            if (
                command_node is not None
                and command_node.command
                and document_node(command_node) is document
            ):
                target_line = command_node.start + 1

        snapshot = self._snapshot_for_edit()
        argv = editor_argv_for(source_path, target_line)
        self._save()
        self._suspend_ui()
        result = None
        error: Optional[BaseException] = None
        try:
            result = subprocess.run(argv, check=False)
        except (OSError, ValueError) as exc:
            error = exc
        finally:
            self._resume_ui()

        if error is not None:
            self.notice = self._t(
                "editor_failed", editor=argv[0], error=error
            )
            return

        try:
            new_root, new_hash = self.reload_documents()
        except Exception as exc:
            self.notice = self._t("reload_failed", error=exc)
            return

        self._restore_after_edit(snapshot, new_root, new_hash)
        if result is not None and result.returncode:
            self.notice = self._t(
                "editor_exit_reload",
                status=result.returncode,
                path=source_path,
            )
        else:
            self.notice = self._t("reloaded", path=source_path)
        self._save()

    # ---------------------------------------------------------------- search

    def _start_search(self) -> None:
        if self.mode == "search":
            return
        self.search_snapshot = SearchSnapshot(
            cursor_id=self.cursor_id,
            expanded=set(self.expanded),
            pane=self.pane,
            command=self.selected_command_id,
            scroll=self.scroll_offset,
            left_offset=self.left_offset,
            notice=self.notice,
        )
        self.mode = "search"
        self.search_scope = "dir" if self.pane == "left" else "page"
        self.search_query = ""
        self.search_results = []
        self.search_result_index = 0
        self.search_offset = 0
        self.notice = ""
        self._ensure_content()
        self._update_search_results()

    def _update_search_results(self) -> None:
        self.search_results = self._compute_search_results()
        self.search_result_index = 0
        self.search_offset = 0
        self.notice = ""

    def _compute_search_results(self) -> List[SearchResult]:
        query = self.search_query
        if not query.strip():
            return []

        if self.search_scope == "dir":
            return [
                SearchResult(
                    text=breadcrumb,
                    node_id=node.id,
                )
                for node, breadcrumb in search_headings(self.root, query)
            ]

        self._ensure_content()
        needle = query.lower()
        results: List[SearchResult] = []
        heading = ""
        group = ""
        for index, line in enumerate(self.content_lines):
            text = "".join(span.text for span in line.spans)
            if line.kind == "heading":
                heading_prefix = (self.style.preview.heading or "▎") + " "
                heading = text
                if heading.startswith(heading_prefix):
                    heading = heading[len(heading_prefix):]
                heading = heading.strip()
                group = ""
            elif line.kind == "group":
                group = text.strip()

            if needle not in text.lower():
                continue
            parts = [part for part in (heading, group) if part]
            location = " › ".join(parts)
            if location:
                location = self._t(
                    "line_location", line=index + 1, location=location
                )
            else:
                location = self._t("line_only", line=index + 1)
            results.append(
                SearchResult(
                    text=text,
                    location=location,
                    command_id=line.command_id,
                    line_index=index,
                    spans=line.spans,
                )
            )
            if len(results) >= 500:
                break
        return results

    def _search_move(self, delta: int) -> None:
        if not self.search_results:
            return
        self.search_result_index = max(
            0,
            min(
                len(self.search_results) - 1,
                self.search_result_index + delta,
            ),
        )
        self._ensure_search_result_visible()
        self.notice = ""

    def _apply_search_result(self) -> None:
        if not self.search_results:
            return
        result = self.search_results[self.search_result_index]

        if self.search_scope == "dir":
            node = find_node(self.root, result.node_id)
            if node is None or node.kind not in HEADING_KINDS:
                self._cancel_search()
                return
            expand_heading_path(node, self.expanded)
            self.cursor_id = node.id
            self.pane = "left"
            self._content_detached = False
            self.content_node_id = None
            self._ensure_content()
            self._ensure_left_visible()
            self.notice = self._t("located", target=node.breadcrumb)
        else:
            self.pane = "right"
            if result.command_id and result.command_id in self.command_ids:
                self.selected_command_id = result.command_id
            if result.line_index >= 0:
                rows = self._layout().inner_rows
                self.scroll_offset = max(
                    0, result.line_index - max(0, rows // 3)
                )
                self._clamp_scroll()
            self.notice = self._t(
                "located", target=result.location or result.text
            )

        self.mode = "nav"
        self.search_scope = ""
        self.search_query = ""
        self.search_results = []
        self.search_result_index = 0
        self.search_offset = 0
        self.search_snapshot = None
        self._save()

    def _cancel_search(self) -> None:
        snapshot = self.search_snapshot
        if snapshot is not None:
            self.cursor_id = snapshot.cursor_id
            self.expanded = set(snapshot.expanded)
            self.pane = snapshot.pane
            self.selected_command_id = snapshot.command
            self.scroll_offset = snapshot.scroll
            self.left_offset = snapshot.left_offset
            self.notice = snapshot.notice
        self.mode = "nav"
        self.search_scope = ""
        self.search_query = ""
        self.search_results = []
        self.search_result_index = 0
        self.search_offset = 0
        self.search_snapshot = None
        self._ensure_content()

    # ---------------------------------------------------------------- mouse

    def _handle_mouse(self) -> Optional[str]:
        try:
            _mouse_id, x, y, _z, bstate = curses.getmouse()
        except curses.error:
            # Motion/drag events carry no button state; drop any pending press
            # so a drag never turns into a selection.
            self._pending_mouse_click = None
            return
        self._debug_log("mouse", (x, y, bstate))
        wheel_up = bool(MOUSE_WHEEL_UP and bstate & MOUSE_WHEEL_UP)
        wheel_down = bool(MOUSE_WHEEL_DOWN and bstate & MOUSE_WHEEL_DOWN)
        if wheel_up or wheel_down:
            self._pending_mouse_click = None
            self._process_mouse(x, y, wheel_up, wheel_down, False)
            return None
        clicked = bool(bstate & MOUSE_CLICKED_EVENTS)
        pressed = bool(bstate & BUTTON1_PRESSED)
        released = bool(bstate & BUTTON1_RELEASED)
        if clicked:
            # ncurses coalesced press+release into a click; the coordinates
            # are the only ones we have.
            double = bool(
                bstate & getattr(curses, "BUTTON1_DOUBLE_CLICKED", 0)
            )
            self._pending_mouse_click = None
            return self._process_mouse(
                x,
                y,
                False,
                False,
                True,
                double=double,
                detect_double=True,
            )
        if pressed:
            # Focus on press so pane switching always responds, but defer item
            # selection to the release so a drag does not move the selection.
            self._focus_pane_at(x, y)
            self._pending_mouse_click = (x, y)
        if released:
            result = None
            if self._pending_mouse_click is not None:
                # Use the press coordinates: Windows Terminal and some
                # trackpads can report the release one cell away from press.
                px, py = self._pending_mouse_click
                result = self._process_mouse(
                    px, py, False, False, True, detect_double=True
                )
            self._pending_mouse_click = None
            return result
        elif not pressed:
            # Any other mouse report (motion/position) cancels a pending click.
            self._pending_mouse_click = None
        return None

    def _outline_icon_hit(self, x: int, depth: int) -> bool:
        """True when the click lands on the disclosure icon or its space."""
        icon_x = self._layout().left_x + 2 + 2 * depth
        return icon_x <= x <= icon_x + 1

    def _focus_pane_at(self, x: int, y: int) -> None:
        """Focus the pane under a mouse press without selecting an item."""
        layout = self._layout()
        if y < layout.top or y >= layout.top + layout.box_h:
            return
        left_area = layout.left_x <= x < layout.left_x + layout.left_w
        right_area = layout.right_x <= x < layout.right_x + layout.right_w
        if left_area:
            changed = self.pane != "left"
            self.pane = "left"
            if changed:
                self.notice = self._t("focus_left")
                self._save()
        elif right_area:
            changed = self.pane != "right"
            self.pane = "right"
            if changed:
                self.notice = self._t("focus_right")
                self._save()

    def _process_mouse(
        self,
        x: int,
        y: int,
        wheel_up: bool,
        wheel_down: bool,
        click: bool,
        double: bool = False,
        detect_double: bool = False,
    ) -> Optional[str]:
        layout = self._layout()
        left_area = layout.left_x <= x < layout.left_x + layout.left_w
        right_area = layout.right_x <= x < layout.right_x + layout.right_w

        # Wheel events are accepted anywhere in the pane's horizontal column,
        # including the title, borders, header and status rows.  Some remote
        # terminals report (0, 0) for wheel events; in that case fall back to
        # the focused pane.
        if wheel_up or wheel_down:
            self._last_click_at = None
            delta = -3 if wheel_up else 3
            if x == 0 and y == 0:
                target_left = self.pane == "left"
            elif left_area:
                target_left = True
            elif right_area:
                target_left = False
            else:
                target_left = self.pane == "left"
            if target_left:
                self.left_offset += delta
                self._clamp_left_offset()
            else:
                self._ensure_content(layout)
                self.scroll_offset += delta
                self._clamp_scroll(layout)
            self.notice = ""
            self._save()
            return

        if not (left_area or right_area):
            return
        if y < layout.top or y >= layout.top + layout.box_h:
            return

        inside_rows = layout.inner_top <= y <= layout.inner_bottom

        if click:
            is_double = double
            if detect_double:
                now = time.monotonic()
                timed_double = (
                    self._last_click_at is not None
                    and now - self._last_click_at <= 0.55
                    and abs(x - self._last_click_x) <= 1
                    and abs(y - self._last_click_y) <= 1
                )
                is_double = is_double or timed_double
                self._last_click_at = None if is_double else now
                self._last_click_x = x
                self._last_click_y = y
            else:
                self._last_click_at = None

            if left_area:
                changed = self.pane != "left"
                self.pane = "left"
                selected = False
                if inside_rows:
                    row = y - layout.inner_top
                    visible = self._visible()
                    index = self.left_offset + row
                    if 0 <= index < len(visible):
                        node, depth = visible[index]
                        icon_hit = self._outline_icon_hit(x, depth)
                        self._select_heading(node)
                        selected = True
                        if icon_hit:
                            # Single click on the disclosure triangle toggles.
                            self._toggle_outline_node(node)
                            self._last_click_at = None
                        elif is_double:
                            self._toggle_outline_node(node)
                self.notice = (
                    self._t("focus_left")
                    if changed and not selected
                    else ""
                )
                self._save()
            elif right_area:
                changed = self.pane != "right"
                self.pane = "right"
                selected = False
                if inside_rows:
                    self._ensure_content(layout)
                    row = y - layout.inner_top
                    index = self.scroll_offset + row
                    if 0 <= index < len(self.content_lines):
                        line = self.content_lines[index]
                        if line.command_id:
                            self.selected_command_id = line.command_id
                            selected = True
                            if is_double:
                                # Double-click a command behaves like Enter.
                                self.notice = ""
                                return self._insert_selected()
                self.notice = (
                    self._t("focus_right")
                    if changed and not selected
                    else ""
                )
                self._save()
        return None

    def _read_escape_sequence(self) -> str:
        """Read the tail of an unrecognized escape sequence.

        Curses reports a lone ESC for escape sequences it does not understand
        (SGR mouse, focus events, bracketed paste, ...).  Treating every such
        ESC as "quit" makes trackpad scrolling or drag-selection close the UI.
        Wait briefly for the rest of the sequence and return it instead.
        """
        if self.stdscr is None:
            return ""
        chars: List[str] = []
        started = time.monotonic()
        deadline = started + 0.09
        try:
            self.stdscr.nodelay(True)
            while time.monotonic() < deadline:
                try:
                    key = self.stdscr.get_wch()
                except curses.error:
                    time.sleep(0.005)
                    continue
                if isinstance(key, str):
                    chars.append(key)
                if self._escape_complete(chars):
                    break
                deadline = time.monotonic() + 0.02
                if len(chars) >= 64 or time.monotonic() - started > 0.35:
                    break
        finally:
            try:
                self.stdscr.nodelay(False)
            except curses.error:
                pass
        return "".join(chars)

    def _escape_complete(self, chars: List[str]) -> bool:
        text = "".join(chars)
        if SGR_MOUSE_RE.match(text):
            return True
        if EXT_MOUSE_RE.match(text):
            return True
        if text in ("[I", "[O"):
            return True
        if text.startswith("[M") and len(text) >= 5:
            return True
        # Bracketed paste / common terminal reports end with '~'.
        if len(text) >= 3 and text.startswith("[") and text.endswith("~"):
            return True
        return False

    def _handle_escape(self) -> Optional[str]:
        sequence = self._read_escape_sequence()
        if sequence:
            self._debug_log("escape", repr(sequence))
            # Focus in/out and other harmless terminal reports.
            if sequence in ("[I", "[O"):
                return None
            if self.mode != "search":
                for match in SGR_MOUSE_FIND_RE.finditer(sequence):
                    code = int(match.group(1))
                    x = int(match.group(2)) - 1
                    y = int(match.group(3)) - 1
                    final = match.group(4)
                    base = code & ~(4 | 8 | 16)  # strip Shift/Alt/Ctrl
                    wheel_code = base & ~32
                    wheel_up = wheel_code == 64
                    wheel_down = wheel_code == 65
                    if wheel_up or wheel_down:
                        self._process_mouse(x, y, wheel_up, wheel_down, False)
                        continue
                    if base & 32:
                        # Motion/drag: keep the pending click for tiny hand
                        # movement, cancel it once the pointer really moved.
                        # Keep mouse reporting enabled so wheel scrolling keeps
                        # working; Ctrl+T is the explicit native-copy toggle.
                        if self._pending_mouse_click is not None:
                            px, py = self._pending_mouse_click
                            if abs(x - px) > 2 or abs(y - py) > 2:
                                self._pending_mouse_click = None
                        continue
                    if final == "M" and (base & 3) == 0:
                        # Focus immediately on press so pane toggling always
                        # responds; defer item selection until release so a
                        # drag does not change the selected item.
                        self._focus_pane_at(x, y)
                        self._pending_mouse_click = (x, y)
                    elif final == "m" and self._pending_mouse_click is not None:
                        px, py = self._pending_mouse_click
                        self._pending_mouse_click = None
                        result = self._process_mouse(
                            px, py, False, False, True, detect_double=True
                        )
                        if result is not None:
                            return result
                for match in EXT_MOUSE_FIND_RE.finditer(sequence):
                    code = int(match.group(1))
                    x = int(match.group(2)) - 1
                    y = int(match.group(3)) - 1
                    base = code & ~(4 | 8 | 16)
                    wheel_code = base & ~32
                    wheel_up = wheel_code == 64
                    wheel_down = wheel_code == 65
                    if wheel_up or wheel_down:
                        self._process_mouse(x, y, wheel_up, wheel_down, False)
                    elif base & 32:
                        if self._pending_mouse_click is not None:
                            px, py = self._pending_mouse_click
                            if abs(x - px) > 2 or abs(y - py) > 2:
                                self._pending_mouse_click = None
                    elif (base & 3) == 0:
                        result = self._process_mouse(
                            x, y, False, False, True, detect_double=True
                        )
                        if result is not None:
                            return result
                # Classic X10 / UTF-8 mouse: ESC [ M Cb Cx Cy.  Curses decodes
                # this on most builds, but Windows Terminal + WSL + SSH can
                # deliver it raw.
                if sequence.startswith("[M") and len(sequence) >= 5:
                    code = ord(sequence[2]) - 32
                    x = ord(sequence[3]) - 33
                    y = ord(sequence[4]) - 33
                    base = code & ~(4 | 8 | 16)
                    wheel_code = base & ~32
                    wheel_up = wheel_code == 64
                    wheel_down = wheel_code == 65
                    if wheel_up or wheel_down:
                        self._process_mouse(x, y, wheel_up, wheel_down, False)
                    elif base & 32:
                        self._pending_mouse_click = None
                    elif (base & 3) == 0:
                        result = self._process_mouse(
                            x, y, False, False, True, detect_double=True
                        )
                        if result is not None:
                            return result
            # Unknown sequences are deliberately ignored rather than quitting.
            return None

        if self.mode == "search":
            self._cancel_search()
            return None
        self._save()
        self.quit = True
        return None

    # ---------------------------------------------------------------- misc

    def _toggle_mouse(self) -> None:
        self.mouse_enabled = not self.mouse_enabled
        self._apply_mouse()
        if self.mouse_enabled:
            self.notice = self._t("mouse_enabled")
        else:
            self.notice = self._t("mouse_disabled")
        self._save()

    def _debug_log(self, kind: str, value) -> None:
        if self._debug_file is None:
            return
        try:
            self._debug_file.write("{0}\t{1}\n".format(kind, value))
            self._debug_file.flush()
        except OSError:
            pass

    def _save(self) -> None:
        save_state(
            self.state_path,
            self.root,
            self.expanded,
            self.cursor_id,
            self.md_hash,
            pane=self.pane,
            command=self.selected_command_id,
            scroll=self.scroll_offset,
            left_offset=self.left_offset,
        )


def run(
    root: Node,
    state_path,
    md_hash: str,
    reload_documents: Optional[Callable[[], Tuple[Node, str]]] = None,
    config: Optional[AppConfig] = None,
) -> Optional[str]:
    return Tui(
        root,
        state_path,
        md_hash,
        reload_documents=reload_documents,
        config=config,
    ).run()


# ---------- CLI ----------
"""Command-line entry point for the in-memory curses help browser."""


import argparse
import hashlib
import os
import pickle
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Sequence

TREE_CACHE_VERSION = 6
DEFAULT_MD_NAME = "plakta.example.md"
PROJECT_MD_NAME = "plakta.md"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _tree_cache_path(md_hash: str) -> Path:
    return parsed_cache_dir() / "tree-v{0}-{1}.pickle".format(
        TREE_CACHE_VERSION, md_hash
    )


def _load_cached_tree(md_hash: str) -> Optional[Node]:
    # Local, user-owned cache written by this program.  The hash in the filename
    # invalidates it whenever the configured Markdown documents change.
    try:
        with _tree_cache_path(md_hash).open("rb") as handle:
            payload = pickle.load(handle)
    except (OSError, pickle.PickleError, EOFError, AttributeError, ValueError, ImportError, TypeError):
        return None
    if (
        isinstance(payload, tuple)
        and len(payload) == 2
        and payload[0] == TREE_CACHE_VERSION
        and isinstance(payload[1], Node)
    ):
        return payload[1]
    return None


def _save_cached_tree(md_hash: str, root: Node) -> None:
    path = _tree_cache_path(md_hash)
    try:
        _write_bytes_atomic(
            path, pickle.dumps((TREE_CACHE_VERSION, root), pickle.HIGHEST_PROTOCOL)
        )
        for old in path.parent.glob("tree-v*-*.pickle"):
            if old != path:
                try:
                    old.unlink()
                except OSError:
                    pass
    except OSError:
        pass


def _load_tree(md_path: Path, text: str, md_hash: str) -> Node:
    cached = _load_cached_tree(md_hash)
    if cached is not None:
        return cached
    root = parse_markdown(text)
    _save_cached_tree(md_hash, root)
    return root


def _documents_hash(documents: Sequence[Tuple[Path, str]]) -> str:
    """Hash all document paths and contents in order."""
    digest = hashlib.sha1()
    for path, text in documents:
        digest.update(str(path.expanduser().resolve()).encode("utf-8"))
        digest.update(b"\0")
        digest.update(text.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _load_documents_tree(
    documents: Sequence[Tuple[Path, str]], md_hash: str
) -> Node:
    cached = _load_cached_tree(md_hash)
    if cached is not None:
        return cached
    specs = [(path.stem, text) for path, text in documents]
    source_paths = [
        str(path.expanduser().resolve()) for path, _text in documents
    ]
    root = parse_markdown_documents(specs, source_paths)
    _save_cached_tree(md_hash, root)
    return root


def _reload_documents(
    paths: Sequence[Path],
    language: str = DEFAULT_LANGUAGE,
) -> Tuple[Node, str]:
    documents = _read_documents(paths, language)
    if documents is None:
        raise OSError(translate(language, "reload_read_error"))
    md_hash = _documents_hash(documents)
    return _load_documents_tree(documents, md_hash), md_hash


def _read_documents(
    paths: Sequence[Path],
    language: str = DEFAULT_LANGUAGE,
) -> Optional[List[Tuple[Path, str]]]:
    documents: List[Tuple[Path, str]] = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            print(
                translate(
                    language, "read_error", path=path, error=exc
                ),
                file=sys.stderr,
            )
            return None
        documents.append((path, text))
    return documents


def _env_md_paths() -> List[Path]:
    """Read PLAKTA_FILES as a colon-separated list of Markdown paths."""
    raw = os.environ.get("PLAKTA_FILES", "")
    if not raw.strip():
        return []
    return [Path(part).expanduser() for part in raw.split(":") if part.strip()]


def _project_md_path() -> Path:
    """The optional project-local manual in the launch working directory."""
    return Path.cwd() / PROJECT_MD_NAME


def _dedupe_md_paths(paths: Sequence[Path]) -> List[Path]:
    """Drop paths that resolve to the same file, preserving first occurrence."""
    seen: Set[Path] = set()
    unique: List[Path] = []
    for path in paths:
        normalized = path.expanduser().resolve()
        if normalized in seen:
            continue
        seen.add(normalized)
        unique.append(path)
    return unique


def _resolve_md_paths(args: argparse.Namespace) -> List[Path]:
    if args.md:
        return [Path(args.md).expanduser()]
    paths = list(_env_md_paths())
    project_path = _project_md_path()
    if project_path.exists():
        paths.append(project_path)
    if paths:
        return _dedupe_md_paths(paths)
    return [Path(__file__).resolve().parent / DEFAULT_MD_NAME]


def _resolve_md(args: argparse.Namespace) -> Path:
    """Return the first configured Markdown path (single-file callers)."""
    return _resolve_md_paths(args)[0]


def _build_parser(language: str = DEFAULT_LANGUAGE) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plakta",
        description=translate(language, "cli_description"),
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help=translate(language, "cli_reset_help"),
    )
    parser.add_argument(
        "--shell-pid",
        default=None,
        help=translate(language, "cli_shell_pid_help"),
    )
    parser.add_argument(
        "--md",
        default=None,
        help=translate(language, "cli_md_help"),
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    config = load_config()
    args = _build_parser(config.language).parse_args(argv)
    shell_pid = args.shell_pid if args.shell_pid else os.getppid()
    md_paths = _resolve_md_paths(args)

    if config.error:
        print(config.error, file=sys.stderr)

    if args.reset:
        removed = reset_state(shell_pid)
        if removed:
            print(
                translate(
                    config.language,
                    "reset_state_done",
                    path=state_path(shell_pid),
                )
            )
        else:
            print(
                translate(
                    config.language,
                    "reset_state_missing",
                    path=state_path(shell_pid),
                )
            )
        return 0

    # Drop state files left behind by shells that have since exited.
    prune_states(shell_pid)

    documents = _read_documents(md_paths, config.language)
    if documents is None:
        return 1

    md_hash = _documents_hash(documents)
    try:
        root = _load_documents_tree(documents, md_hash)
    except Exception as exc:  # Markdown parser or cache failure is fatal.
        print(
            translate(config.language, "parse_error", error=exc),
            file=sys.stderr,
        )
        return 1
    if not root.children:
        print(
            translate(
                config.language,
                "no_headings",
                paths=", ".join(map(str, md_paths)),
            ),
            file=sys.stderr,
        )
        return 1

    try:
        command = run(
            root=root,
            state_path=state_path(shell_pid),
            md_hash=md_hash,
            reload_documents=lambda: _reload_documents(
                md_paths, config.language
            ),
            config=config,
        )
    except KeyboardInterrupt:
        return 130

    if command:
        sys.stdout.write(command + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
