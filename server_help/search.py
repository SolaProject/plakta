"""Full-content search support.

Search is not limited to expanded nodes: every node is offered with a breadcrumb
for context, and the node's full Markdown body is included as a hidden search
field so fzf can match text that is not in the title.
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

    Each line has three tab-separated fields:
      id, visible breadcrumb, hidden full text
    fzf is configured with --with-nth=2 and --nth=2,3.
    """
    entries: List[Tuple[Node, str]] = []
    for node in all_nodes(root):
        visible = node.breadcrumb
        body = _CMD_MARKER_RE.sub(" ", node.content)
        hidden = _one_line(node.title + " " + body)
        line = SEP.join((node.id, visible, hidden))
        entries.append((node, line))
    return entries


def entry_index(node: Node, entries: List[Tuple[Node, str]]) -> int:
    for index, (candidate, _line) in enumerate(entries):
        if candidate.id == node.id:
            return index
    return 0
