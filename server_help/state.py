"""Per-shell-session browse state.

State is saved under ~/.cache/server-help and keyed by the interactive shell's
PID, so different SSH windows do not overwrite each other.  No daemon or
database is involved.

Version 2 stores the focused container in addition to the cursor and expanded
IDs.  Version 1 files are ignored so an upgrade starts with the requested
all-collapsed top-level view.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Set, Tuple

from .navigation import (
    default_expanded,
    find_node,
    first_selectable,
    is_descendant,
    resolve_focus,
    reveal_under,
    visible_nodes,
)
from .parser import Node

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


def _session_key(shell_pid: Optional[object]) -> str:
    name = state_filename(shell_pid)
    if name.startswith("state-") and name.endswith(".json"):
        return name[len("state-") : -len(".json")]
    return "default"


def session_list_path(shell_pid: Optional[object]) -> Path:
    """Candidate list written by the transform helper for reload-sync."""
    return cache_dir() / "nav-{0}.list".format(_session_key(shell_pid))


def session_result_path(shell_pid: Optional[object]) -> Path:
    """One-shot result file used by the single-process fzf mode."""
    return cache_dir() / "nav-{0}.result.json".format(_session_key(shell_pid))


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
    """Atomically persist state; failures must not break navigation."""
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
