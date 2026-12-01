"""Case-insensitive fuzzy search over the in-memory help tree."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .parser import Node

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


def all_nodes(root: Node) -> List[Tuple[Node, str]]:
    return [
        (node, node.breadcrumb)
        for node in root.walk()
        if node.kind != "root"
    ]


def search_nodes(root: Node, query: str) -> List[Tuple[Node, str]]:
    """Return (node, breadcrumb) results sorted by fuzzy relevance."""
    entries = all_nodes(root)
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
