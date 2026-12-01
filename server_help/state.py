"""Per-shell-session browse state.

State is saved under ~/.cache/server-help and keyed by the interactive shell's
PID, so different SSH windows do not overwrite each other.  No daemon or
database is involved.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Optional, Set, Tuple

from .navigation import default_expanded, find_node, first_selectable, reveal
from .parser import Node

STATE_VERSION = 1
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
) -> Tuple[Set[str], Optional[str]]:
    """Restore (expanded, cursor), falling back safely on bad/stale data."""
    expanded = default_expanded(root)
    cursor_node = first_selectable(root)

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        data = None

    if isinstance(data, dict):
        raw_expanded = data.get("expanded", [])
        if isinstance(raw_expanded, list):
            valid = {node.id for node in root.walk() if node.kind != "root"}
            expanded = {str(item) for item in raw_expanded if str(item) in valid}
            # Always keep top-level categories open if saved state was empty.
            if not expanded and root.children:
                expanded = default_expanded(root)

        restored = find_node(root, str(data.get("cursor") or ""))
        if restored is not None:
            cursor_node = restored

    if cursor_node is not None:
        reveal(cursor_node, expanded)
    else:
        cursor_node = first_selectable(root)

    # Content edits can remove the saved node; fall back to a sane view.
    if cursor_node is not None:
        visible = {node.id for node in root.walk()}
        if cursor_node.id not in visible:
            cursor_node = first_selectable(root)

    return expanded, cursor_node.id if cursor_node else None


def save_state(
    path: Path,
    root: Node,
    expanded: Set[str],
    cursor: Optional[str],
    md_hash: str,
) -> None:
    """Atomically persist state; failures must not break navigation."""
    valid = {node.id for node in root.walk() if node.kind != "root"}
    payload = {
        "version": STATE_VERSION,
        "md_hash": md_hash,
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
