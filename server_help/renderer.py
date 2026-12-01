"""Render help content into the real terminal with Rich.

Long-form reading intentionally happens outside fzf so the user can use native
terminal mouse selection and copy (under tmux, hold Shift while dragging).
"""

from __future__ import annotations

import os
import re
import sys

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
    """Wait for any single key, not just Enter.

    Reading a page used to call input(); then arrow keys/Esc appeared to do
    nothing and only Ctrl+C escaped.  Raw one-byte reading fixes that.  The
    terminal is always restored, and pending escape-sequence bytes are
    flushed so they do not leak into the next fzf invocation.
    """
    console.print("\n[dim]按任意键返回导航…[/] ", end="")

    try:
        import termios
    except ImportError:  # pragma: no cover - target is Linux/macOS
        try:
            console.input()
        except (EOFError, KeyboardInterrupt):
            pass
        return

    try:
        fd = sys.stdin.fileno()
        if not sys.stdin.isatty():
            raise OSError("stdin is not a tty")
        old_attrs = termios.tcgetattr(fd)
        new_attrs = termios.tcgetattr(fd)
        new_attrs[3] &= ~(termios.ICANON | termios.ECHO)
        new_attrs[6][termios.VMIN] = 1
        new_attrs[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSADRAIN, new_attrs)
        try:
            os.read(fd, 1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_attrs)
            termios.tcflush(fd, termios.TCIFLUSH)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError):
        try:
            console.input()
        except (EOFError, KeyboardInterrupt):
            pass
