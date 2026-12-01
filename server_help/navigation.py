"""Tree visibility, focus, expansion and cursor helpers.

Two navigation gestures are intentionally different:

* Enter on a container enters it: the view is focused on that node and only
  its children are shown.  This is a drill-down, not an inline expansion.
* Right expands a container in place inside the current focused view.

fzf has no tree widget, so Python flattens the currently visible nodes before
each fzf invocation.  Groups are always expanded and act as labels.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Set, Tuple

from .parser import Node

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
