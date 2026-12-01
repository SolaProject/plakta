"""Parse help.md into a navigable content tree.

The Markdown file is the single source of truth.  Navigation structure comes
from headings and list items, never from a separate menu/config file.

Command entries are marked with a trailing HTML comment:

    - 查看运行中容器：`docker ps` <!-- cmd -->

The comment is invisible in rendered Markdown.  The command is the last inline
code span in the marked list item, so descriptions may contain other inline
code without becoming insertable commands.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from markdown_it import MarkdownIt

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
    """Assign stable, content-derived IDs used by saved state."""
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
