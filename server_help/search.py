"""Full-content search support.

Search is not limited to expanded nodes: every node is offered with a breadcrumb
for context, and the node's own Markdown body is appended to the visible fzf
line.  Container nodes use `own_content` (excluding descendants), so searching
for a leaf does not also match every ancestor.
"""

from __future__ import annotations

import re
from typing import List, Tuple

from .parser import Node
from .navigation import all_nodes

SEP = "\t"
_CMD_MARKER_RE = re.compile(r"[ \t]*<!--[ \t]*cmd[ \t]*-->[ \t]*", re.IGNORECASE)


def _one_line(value: str) -> str:
    return " ".join(value.replace("\t", " ").split())


def search_entries(root: Node) -> List[Tuple[Node, str]]:
    """Return (node, fzf line) pairs.

    Each line has two tab-separated fields:
      id, breadcrumb + searchable body
    fzf is configured with --with-nth=2 and --nth=2, so the id stays hidden
    while the body remains searchable (fzf's --nth cannot reach a field hidden
    by --with-nth).
    """
    entries: List[Tuple[Node, str]] = []
    for node in all_nodes(root):
        visible = node.breadcrumb
        body = _one_line(_CMD_MARKER_RE.sub(" ", node.own_content))
        if body and body not in visible:
            visible = "{0}  —  {1}".format(visible, body)
        line = SEP.join((node.id, visible))
        entries.append((node, line))
    return entries


def entry_index(node: Node, entries: List[Tuple[Node, str]]) -> int:
    for index, (candidate, _line) in enumerate(entries):
        if candidate.id == node.id:
            return index
    return 0
