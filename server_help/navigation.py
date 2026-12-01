"""Tree visibility, expansion and cursor helpers.

fzf has no tree widget, so Python flattens the currently visible nodes before
each fzf invocation.  Categories and sections are collapsible; groups are
always expanded and act as labels inside a section.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Set, Tuple

from .parser import Node

CONTAINER_KINDS = ("category", "section", "group")


def default_expanded(root: Node) -> Set[str]:
    """Initial view: top-level categories open, sections closed."""
    return {child.id for child in root.children if child.kind == "category"}


def first_selectable(root: Node) -> Optional[Node]:
    return root.children[0] if root.children else None


def find_node(root: Node, node_id: Optional[str]) -> Optional[Node]:
    if not node_id:
        return None
    for node in root.walk():
        if node.id == node_id:
            return node
    return None


def visible_nodes(root: Node, expanded: Set[str]) -> List[Tuple[Node, int]]:
    """Return (node, depth) pairs in display order.

    Groups have no independent collapse state: once the parent section is open,
    a group's entries are visible too.  This keeps the tree predictable and
    avoids an extra keypress for every group.
    """
    result: List[Tuple[Node, int]] = []

    def visit(parent: Node, depth: int) -> None:
        for child in parent.children:
            result.append((child, depth))
            if child.kind == "group" or child.id in expanded:
                visit(child, depth + 1)

    visit(root, 0)
    return result


def reveal(node: Node, expanded: Set[str]) -> Set[str]:
    """Expand every container ancestor so the node becomes visible."""
    for ancestor in node.ancestors():
        if ancestor.kind in CONTAINER_KINDS:
            expanded.add(ancestor.id)
    return expanded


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
