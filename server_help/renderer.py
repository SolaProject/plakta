"""Render help content into the real terminal with Rich.

Long-form reading intentionally happens outside fzf so the user can use native
terminal mouse selection and copy (under tmux, hold Shift while dragging).
"""

from __future__ import annotations

import re

from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape

from .parser import Node

# Only consume spaces/tabs around the marker.  Using \s here would also eat the
# newline at the end of each list item and merge the whole list into a paragraph.
_CMD_MARKER_RE = re.compile(r"[ \t]*<!--[ \t]*cmd[ \t]*-->[ \t]*", re.IGNORECASE)


def clean_markdown(text: str) -> str:
    return _CMD_MARKER_RE.sub(" ", text).strip()


def render_node(console: Console, node: Node) -> None:
    console.print()
    console.rule(escape(node.breadcrumb), style="cyan", align="left")
    body = clean_markdown(node.content)
    if not body:
        body = node.title
    console.print(
        Markdown(
            body,
            code_theme="monokai",
            hyperlinks=False,
            justify="left",
        )
    )
    console.print()


def wait_for_enter(console: Console) -> None:
    try:
        console.input("\n[dim]按 Enter 返回导航…[/] ")
    except (EOFError, KeyboardInterrupt):
        # Ctrl+C while reading should return to navigation, not corrupt the tty.
        pass
