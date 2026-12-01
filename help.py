#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "rich>=13.7",
#   "markdown-it-py>=3.0",
# ]
# ///

from __future__ import annotations

import argparse
import curses
import hashlib
import json
import locale
import os
import pickle
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, List, Optional, Sequence, Set, Tuple

from markdown_it import MarkdownIt

# ---------- Parser ----------
"""Parse help.md into a navigable content tree.

The Markdown file is the single source of truth.  Navigation structure comes
from headings and list items, never from a separate menu/config file.

Command entries are marked with a trailing HTML comment:

    - 查看运行中容器：`docker ps` <!-- cmd -->

The comment is invisible in rendered Markdown.  The command is the last inline
code span in the marked list item, so descriptions may contain other inline
code without becoming insertable commands.
"""


import hashlib
import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional


CMD_MARKER_RE = re.compile(r"^<!--\s*cmd\s*-->$", re.IGNORECASE)


@dataclass
class Node:
    """One node in the help tree."""

    kind: str  # root | category | section | group | entry
    title: str
    id: str = ""
    parent: Optional["Node"] = None
    children: List["Node"] = field(default_factory=list)
    command: Optional[str] = None
    start: int = 0
    end: int = 0
    content: str = ""
    own_content: str = ""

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


def _extract_command(inline) -> Optional[str]:
    """Return the command for a marked entry, else None.

    Only entries with the explicit `<!-- cmd -->` marker are eligible.  This
    prevents paths, keybindings, and parameters from being treated as commands.
    """
    marked = False
    codes: List[str] = []
    for child in inline.children or []:
        if child.type == "html_inline" and CMD_MARKER_RE.match(child.content.strip()):
            marked = True
        elif child.type == "code_inline" and child.content.strip():
            codes.append(child.content.strip())
    if not marked or not codes:
        return None
    # The command is the last code span, so a description may contain inline
    # code before it (e.g. "查看 `nginx` 状态：`systemctl status nginx`").
    return codes[-1]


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

    root = Node(kind="root", title="帮助")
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
    """Initial view: nothing expanded, only top-level categories visible."""
    return set()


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

# ---------- State ----------
"""Per-shell-session browse 

State is saved under ~/.cache/server-help and keyed by the interactive shell's
PID, so different SSH windows do not overwrite each other.  No daemon or
database is involved.

Version 2 stores the focused container in addition to the cursor and expanded
IDs.  Version 1 files are ignored so an upgrade starts with the requested
all-collapsed top-level view.
"""


import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Set, Tuple


STATE_VERSION = 2
_SAFE_ID_RE = re.compile(r"[^0-9A-Za-z_.-]")


def cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    if base:
        return Path(base) / "server-help"
    return Path.home() / ".cache" / "server-help"


def state_filename(shell_pid: Optional[object]) -> str:
    if shell_pid is None or str(shell_pid).strip() == "":
        return "state-default.json"
    safe = _SAFE_ID_RE.sub("_", str(shell_pid).strip())
    return "state-{0}.json".format(safe)


def state_path(shell_pid: Optional[object]) -> Path:
    return cache_dir() / state_filename(shell_pid)


def load_state(
    path: Path, root: Node, md_hash: str
) -> Tuple[Set[str], Optional[str], Node]:
    """Restore (expanded, cursor, focus), falling back safely on bad data."""
    expanded = default_expanded(root)
    focus = root
    cursor_node = first_selectable(root, focus)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = None

    if isinstance(data, dict) and data.get("version") == STATE_VERSION:
        focus = resolve_focus(root, str(data.get("focus") or ""))
        if not focus.children and focus.kind != "root":
            focus = root

        raw_expanded = data.get("expanded", [])
        if isinstance(raw_expanded, list):
            valid = {node.id for node in root.walk() if node.kind != "root"}
            expanded = {str(item) for item in raw_expanded if str(item) in valid}

        restored = find_node(root, str(data.get("cursor") or ""))
        if restored is not None and is_descendant(restored, focus):
            cursor_node = restored

    if cursor_node is not None:
        reveal_under(cursor_node, focus, expanded)
    else:
        cursor_node = first_selectable(root, focus)

    # Content edits or a stale focus can make the saved cursor unreachable.
    visible_ids = {
        node.id for node, _depth in visible_nodes(root, expanded, focus)
    }
    if cursor_node is not None and cursor_node.id not in visible_ids:
        cursor_node = first_selectable(root, focus)

    return expanded, cursor_node.id if cursor_node else None, focus


def save_state(
    path: Path,
    root: Node,
    expanded: Set[str],
    cursor: Optional[str],
    md_hash: str,
    focus: Optional[Node] = None,
) -> None:
    """Atomically persist state; failures must not break """
    valid = {node.id for node in root.walk() if node.kind != "root"}
    focus = focus or root
    payload = {
        "version": STATE_VERSION,
        "md_hash": md_hash,
        "focus": focus.id,
        "expanded": sorted(item for item in expanded if item in valid),
        "cursor": cursor if cursor in valid else None,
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

# ---------- Renderer ----------
"""Render help content into the real terminal with Rich.

Long-form reading intentionally happens outside the curses TUI so the user can
use native terminal mouse selection and copy (under tmux, hold Shift).
"""


import os
import re
import sys



# Only consume spaces/tabs around the marker.  Using \s here would also eat the
# newline at the end of each list item and merge the whole list into a paragraph.
_CMD_MARKER_RE = re.compile(r"[ \t]*<!--[ \t]*cmd[ \t]*-->[ \t]*", re.IGNORECASE)


def clean_markdown(text: str) -> str:
    return _CMD_MARKER_RE.sub(" ", text).strip()


def render_node(console: Console, node: Node) -> None:
    from rich.markdown import Markdown
    from rich.markup import escape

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
    flushed so they do not leak into the next curses invocation.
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

# ---------- TUI ----------
"""Curses-based tree TUI.

The entire Markdown tree lives in memory for the lifetime of the process.  Keys
update the in-memory focus/expansion/cursor and redraw immediately; there is no
fzf process, per-key helper, or re-reading of help.md.

Reading a help body temporarily leaves curses so Rich can print into the normal
terminal (native mouse selection/copy) and then restores the curses screen.
"""


import curses
import locale
import os
import sys
from typing import Callable, List, Optional, Tuple


HEADER = "Enter 进入/阅读  ←/→ 折叠/展开  Backspace 上级  Ctrl+O 全文  Ctrl+S 搜索  Ctrl+R 根  Esc 退出"
SEARCH_HEADER = "Enter 定位  ↑/↓ 选择  Backspace 删除  Ctrl+U 清空  Esc 返回"


class Tui:
    def __init__(
        self,
        root: Node,
        state_path,
        md_hash: str,
        pick: bool,
        on_read: Callable[[Node], None],
    ):
        self.root = root
        self.state_path = state_path
        self.md_hash = md_hash
        self.pick = pick
        self.on_read = on_read

        expanded, cursor, focus = load_state(state_path, root, md_hash)
        self.expanded = expanded
        self.focus = focus
        self.cursor_id = cursor
        self.mode = "nav"
        self.query = ""
        self.results: List[Tuple[Node, str]] = []
        self.result_index = 0
        self.offset = 0
        self.notice = ""
        self.quit = False
        self.stdscr = None
        # Fallbacks for terminals without 256-color support.
        self.selected_attr = curses.A_REVERSE
        self.accent_attr = curses.A_REVERSE | curses.A_BOLD

    # ---------------------------------------------------------------- lifecycle

    def _redirect_tty(self):
        """Point stdin/stdout at /dev/tty while curses is active.

        In --pick mode stdout is a command-substitution pipe; curses must draw
        on the real terminal instead.  stderr is left alone so Rich reading
        pages still go where the caller expects.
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
                while True:
                    self.draw()
                    try:
                        key = self.stdscr.get_wch()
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
            curses.noraw()
            curses.echo()
        except curses.error:
            pass
        try:
            curses.endwin()
        except curses.error:
            pass

    def _init_colors(self) -> None:
        if not curses.has_colors():
            return
        try:
            curses.start_color()
            curses.use_default_colors()
        except curses.error:
            return
        if curses.COLORS >= 256:
            # xterm 256 palette: 236 is exactly #303030.  #d79921 has no exact
            # entry; 172 (#d78700) is the closest orange/yellow.
            try:
                curses.init_pair(1, -1, 236)   # selected text, #303030 bg
                curses.init_pair(2, 172, 236)  # accent block on same bg
                self.selected_attr = curses.color_pair(1)
                self.accent_attr = curses.color_pair(2)
                return
            except curses.error:
                pass
        try:
            curses.init_pair(2, curses.COLOR_YELLOW, -1)
            self.accent_attr = curses.color_pair(2) | curses.A_REVERSE | curses.A_BOLD
        except curses.error:
            pass

    # ---------------------------------------------------------------- drawing

    def _safe(self, y: int, x: int, text: str, attr: int = 0) -> None:
        height, width = self.stdscr.getmaxyx()
        if y < 0 or y >= height or x >= width:
            return
        try:
            self.stdscr.addnstr(y, x, text, max(1, width - x - 1), attr)
        except curses.error:
            pass

    def _draw_row(self, y: int, text: str, selected: bool) -> None:
        height, width = self.stdscr.getmaxyx()
        if selected:
            # Fill the whole row with #303030, then put the accent block in the
            # reserved left gutter and the text on top of the same background.
            try:
                self.stdscr.addnstr(
                    y, 0, " " * max(1, width), max(1, width), self.selected_attr
                )
            except curses.error:
                pass
            self._safe(y, 0, "▍", self.accent_attr)
            self._safe(y, 1, text, self.selected_attr)
        else:
            self._safe(y, 1, text, 0)

    def _node_icon(self, node: Node) -> str:
        if node.kind in ("category", "section"):
            if not node.children:
                return "￭"
            return "▼" if node.id in self.expanded else "▶"
        if node.kind == "group":
            # Bold group labels are non-command items, even though their
            # entries are nested below them.
            return "￭"
        if node.kind == "entry" and node.command:
            return "$"
        return "￭"

    def _visible(self) -> List[Tuple[Node, int]]:
        return visible_nodes(self.root, self.expanded, self.focus)

    def _cursor_node(self) -> Optional[Node]:
        visible = self._visible()
        for node, _depth in visible:
            if node.id == self.cursor_id:
                return node
        return visible[0][0] if visible else None

    def _cursor_index(self) -> int:
        visible = self._visible()
        for index, (node, _depth) in enumerate(visible):
            if node.id == self.cursor_id:
                return index
        return 0

    def _body_bounds(self) -> Tuple[int, int]:
        height, _width = self.stdscr.getmaxyx()
        top = 2
        bottom = max(top + 1, height - 1)
        return top, bottom

    def _scroll(self, selected: int, total: int, top: int, bottom: int) -> None:
        rows = max(1, bottom - top)
        if selected < self.offset:
            self.offset = selected
        elif selected >= self.offset + rows:
            self.offset = selected - rows + 1
        maximum = max(0, total - rows)
        self.offset = max(0, min(self.offset, maximum))

    def draw(self) -> None:
        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 4 or width < 20:
            self._safe(0, 0, "终端太小", curses.A_BOLD)
            self.stdscr.refresh()
            return

        if self.mode == "search":
            self._draw_search(height, width)
        else:
            self._draw_nav(height, width)
        self.stdscr.refresh()

    def _draw_nav(self, height: int, width: int) -> None:
        location = "根目录" if self.focus.kind == "root" else self.focus.breadcrumb
        self._safe(0, 0, "位置: " + location, curses.A_BOLD)
        self._safe(1, 0, HEADER, curses.A_DIM)

        visible = self._visible()
        top, bottom = self._body_bounds()
        selected = self._cursor_index()
        self._scroll(selected, len(visible), top, bottom)

        rows = bottom - top
        for row in range(rows):
            index = self.offset + row
            if index >= len(visible):
                break
            node, depth = visible[index]
            text = "  " * depth + self._node_icon(node) + " " + node.title
            self._draw_row(top + row, text, index == selected)

        footer = self.notice or "{0} 项 · 位置 {1}".format(
            len(visible), selected + 1
        )
        self._safe(height - 1, 0, footer, curses.A_DIM)

    def _draw_search(self, height: int, width: int) -> None:
        query_text = "搜索: " + self.query + "▏"
        self._safe(0, 0, query_text, curses.A_BOLD)
        self._safe(1, 0, SEARCH_HEADER, curses.A_DIM)

        top, bottom = self._body_bounds()
        self._scroll(self.result_index, len(self.results), top, bottom)
        rows = bottom - top
        for row in range(rows):
            index = self.offset + row
            if index >= len(self.results):
                break
            node, breadcrumb = self.results[index]
            self._draw_row(
                top + row, breadcrumb, index == self.result_index
            )

        footer = "{0} 条结果".format(len(self.results))
        if self.notice:
            footer = footer + " · " + self.notice
        self._safe(height - 1, 0, footer, curses.A_DIM)

    # ---------------------------------------------------------------- keys

    def handle(self, key) -> Optional[str]:
        if key == curses.KEY_RESIZE:
            self.offset = 0
            return None
        if key == "\x03":  # Ctrl+C
            self._save()
            self.quit = True
            return None
        if self.mode == "search":
            return self._handle_search(key)
        return self._handle_nav(key)

    def _is_enter(self, key) -> bool:
        return key in (curses.KEY_ENTER, "\n", "\r")

    def _handle_nav(self, key) -> Optional[str]:
        if key == curses.KEY_UP:
            self._move(-1)
        elif key == curses.KEY_DOWN:
            self._move(1)
        elif key == curses.KEY_LEFT:
            self._left()
        elif key == curses.KEY_RIGHT:
            self._right()
        elif key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
            self._back()
        elif self._is_enter(key):
            return self._enter()
        elif key == "\x1b":
            self._save()
            self.quit = True
        elif key == "\x13":  # Ctrl+S
            self._start_search()
        elif key == "\x12":  # Ctrl+R
            self._root()
        elif key == "\x0f":  # Ctrl+O
            self._read_current()
        return None

    def _handle_search(self, key) -> Optional[str]:
        if key == curses.KEY_UP:
            self._search_move(-1)
        elif key == curses.KEY_DOWN:
            self._search_move(1)
        elif self._is_enter(key):
            self._search_select()
        elif key == "\x1b":
            self.mode = "nav"
            self.notice = "已返回导航"
        elif key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
            if self.query:
                self.query = self.query[:-1]
                self._update_search()
        elif key == "\x15":  # Ctrl+U
            self.query = ""
            self._update_search()
        elif key == "\x0f":
            if self.results:
                self._read_node(self.results[self.result_index][0])
        elif isinstance(key, str) and key.isprintable():
            self.query += key
            self._update_search()
        return None

    def _move(self, delta: int) -> None:
        visible = self._visible()
        if not visible:
            return
        index = self._cursor_index()
        index = max(0, min(len(visible) - 1, index + delta))
        self.cursor_id = visible[index][0].id
        self.notice = ""

    def _search_move(self, delta: int) -> None:
        if not self.results:
            return
        self.result_index = max(
            0, min(len(self.results) - 1, self.result_index + delta)
        )
        self.notice = ""

    # ---------------------------------------------------------------- actions

    def _save(self) -> None:
        save_state(
            self.state_path,
            self.root,
            self.expanded,
            self.cursor_id,
            self.md_hash,
            self.focus,
        )

    def _enter(self) -> Optional[str]:
        node = self._cursor_node()
        if node is None:
            return None
        if node.kind in ("category", "section", "group") and node.children:
            self.focus = node
            self.expanded.clear()
            self.cursor_id = node.children[0].id
            self.notice = "已进入：{0}".format(node.title)
            self._save()
            return None
        if node.kind == "entry":
            if self.pick:
                if node.command:
                    self._save()
                    return node.command
                self.notice = "该条目没有可插入命令"
            else:
                # Browse mode: Enter shows the full content for every entry,
                # including command entries.  Ctrl+G is still the insert path.
                self._read_node(node)
        elif self.pick:
            self.notice = "该节点没有可插入命令；Ctrl+O 阅读"
        else:
            self._read_node(node)
        self._save()
        return None

    def _right(self) -> None:
        node = self._cursor_node()
        if node is None:
            return
        if node.kind in ("category", "section"):
            expand(node, self.expanded)
        self.notice = ""
        self._save()

    def _left(self) -> None:
        node = self._cursor_node()
        if node is None:
            return
        if not collapse(node, self.expanded):
            if self.focus.kind != "root":
                old_focus = self.focus
                self.focus = focus_parent(self.focus, self.root)
                self.cursor_id = old_focus.id
                self.notice = "已返回：{0}".format(
                    "根目录"
                    if self.focus.kind == "root"
                    else self.focus.title
                )
        self._save()

    def _back(self) -> None:
        if self.focus.kind == "root":
            self.notice = "已在根目录"
            return
        old_focus = self.focus
        self.focus = focus_parent(self.focus, self.root)
        self.cursor_id = old_focus.id
        self.notice = "已返回：{0}".format(
            "根目录" if self.focus.kind == "root" else self.focus.title
        )
        self._save()

    def _root(self) -> None:
        self.focus = self.root
        self.expanded.clear()
        first = first_selectable(self.root, self.focus)
        self.cursor_id = first.id if first else None
        self.notice = "已返回根目录"
        self._save()

    def _read_current(self) -> None:
        node = self._cursor_node()
        if node is not None:
            self._read_node(node)

    def _read_node(self, node: Node) -> None:
        self._save()
        try:
            curses.def_prog_mode()
            curses.endwin()
            self.on_read(node)
        finally:
            try:
                curses.reset_prog_mode()
            except curses.error:
                pass
            if self.stdscr is not None:
                self.stdscr.clear()

    def _start_search(self) -> None:
        self.mode = "search"
        self.query = ""
        self.notice = ""
        self._update_search()

    def _update_search(self) -> None:
        self.results = search_nodes(self.root, self.query)
        self.result_index = 0
        self.offset = 0
        self.notice = ""

    def _search_select(self) -> None:
        if not self.results:
            return
        node = self.results[self.result_index][0]
        parent = node.parent
        self.focus = parent if parent is not None else self.root
        if self.focus.kind == "root":
            self.focus = self.root
        self.expanded.clear()
        self.cursor_id = node.id
        self.mode = "nav"
        self.notice = "已定位：{0}".format(node.breadcrumb)
        self._save()


def run(
    root: Node,
    state_path,
    md_hash: str,
    pick: bool,
    on_read: Callable[[Node], None],
) -> Optional[str]:
    return Tui(root, state_path, md_hash, pick, on_read).run()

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

TREE_CACHE_VERSION = 2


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
    return cache_dir() / "tree-v{0}-{1}.pickle".format(
        TREE_CACHE_VERSION, md_hash
    )


def _load_cached_tree(md_hash: str) -> Optional[Node]:
    # Local, user-owned cache written by this program.  The hash in the filename
    # invalidates it whenever help.md changes.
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="help",
        description="Linux 服务器交互式帮助工具（curses + Rich）",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--pick",
        action="store_true",
        help="命令选择模式：仅把选中命令写到标准输出，供 Bash Widget 插入",
    )
    action.add_argument(
        "--reset",
        action="store_true",
        help="删除当前 Shell 会话保存的浏览状态",
    )
    parser.add_argument(
        "--shell-pid",
        default=None,
        help="当前交互式 Shell 的 PID（默认使用父进程 PID）",
    )
    parser.add_argument(
        "--md",
        default=None,
        help="帮助 Markdown 文件路径（默认使用程序目录下的 help.md）",
    )
    return parser


def _resolve_md(args: argparse.Namespace) -> Path:
    if args.md:
        return Path(args.md).expanduser()
    env_path = os.environ.get("SERVER_HELP_MD")
    if env_path:
        return Path(env_path).expanduser()
    return Path(__file__).resolve().parent / "help.md"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    shell_pid = args.shell_pid if args.shell_pid else os.getppid()
    md_path = _resolve_md(args)

    if args.reset:
        removed = reset_state(shell_pid)
        if removed:
            print("已重置浏览状态：{0}".format(state_path(shell_pid)))
        else:
            print("没有找到浏览状态：{0}".format(state_path(shell_pid)))
        return 0

    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError as exc:
        print("无法读取帮助文件 {0}：{1}".format(md_path, exc), file=sys.stderr)
        return 1

    md_hash = hashlib.sha1(text.encode("utf-8")).hexdigest()
    root = _load_tree(md_path, text, md_hash)
    if not root.children:
        print("帮助文件没有可导航的 ## / ### 标题：{0}".format(md_path), file=sys.stderr)
        return 1

    # Import Rich only for the reading view; the navigation loop is plain curses.
    from rich.console import Console

    console = Console(file=sys.stderr if args.pick else sys.stdout)

    def on_read(node: Node) -> None:

        render_node(console, node)
        wait_for_enter(console)

    try:
        command = run(
            root=root,
            state_path=state_path(shell_pid),
            md_hash=md_hash,
            pick=args.pick,
            on_read=on_read,
        )
    except KeyboardInterrupt:
        return 130

    if args.pick and command:
        sys.stdout.write(command + "\n")
    return 0

if __name__ == "__main__":
    sys.exit(main())
