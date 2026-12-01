"""Command-line entry point and fzf interaction loop.

The v1 design deliberately relaunches fzf for each action.  Python owns the
tree, expansion state and cursor; fzf only displays the current list and
reports the chosen key/line.  This is much easier to reason about than a
single-window reload state machine.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Sequence, Set, Tuple

# Rich is expensive to import and is not needed by the per-key fzf helper.
# Keep it out of the helper's startup path.
if TYPE_CHECKING:
    from rich.console import Console

from . import navigation, search, state
from .parser import Node, parse_markdown

NAV_KEYS = ["ctrl-o", "ctrl-s", "ctrl-r", "esc"]
LEFT_MARK = "__LEFT__"
RIGHT_MARK = "__RIGHT__"

HEADER = (
    "Enter 进入/阅读 · ←/→ 折叠/展开 · Ctrl+O 全文 · "
    "Ctrl+S 搜索 · Ctrl+R 根目录 · Esc 退出"
)
PICK_HEADER = (
    "Enter 插入命令 · ←/→ 折叠/展开 · Ctrl+O 全文 · "
    "Ctrl+S 搜索 · Ctrl+R 根目录 · Esc 取消"
)


TRANSFORM_MIN_VERSION = (0, 45, 0)
FZF_ACTION_KEYS = ("right", "left", "enter", "ctrl-o", "ctrl-s", "ctrl-r", "esc")
TREE_CACHE_VERSION = 1


class FzfError(RuntimeError):
    pass


def _parse_version(text: str) -> Optional[Tuple[int, int, int]]:
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    if not match:
        return None
    return tuple(int(part) for part in match.groups())


def _fzf_version() -> Optional[Tuple[int, int, int]]:
    if not shutil.which("fzf"):
        return None
    try:
        completed = subprocess.run(
            ["fzf", "--version"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return _parse_version(completed.stdout)


def _supports_single_process(version: Optional[Tuple[int, int, int]]) -> bool:
    # transform() was added in fzf 0.45.0; reload-sync and pos are older.
    return version is not None and version >= TRANSFORM_MIN_VERSION


def _icon(node: Node, expanded: Set[str]) -> str:
    if node.kind in ("category", "section"):
        return "▾" if node.id in expanded else "▸"
    if node.kind == "group":
        return "◆"
    if node.kind == "entry" and node.command:
        return "⌘"
    return "•"


def _navigation_lines(
    root: Node, expanded: Set[str], focus: Node
) -> Tuple[List[Tuple[Node, int]], List[str]]:
    visible = navigation.visible_nodes(root, expanded, focus)
    lines = []
    for node, depth in visible:
        display = "{0}{1} {2}".format(
            "  " * depth, _icon(node, expanded), node.title
        )
        lines.append("{0}\t{1}".format(node.id, display))
    return visible, lines


def _fzf(
    lines: Sequence[str],
    header: str,
    prompt: str,
    start_index: int = 0,
    expect_keys: Optional[Sequence[str]] = None,
) -> Tuple[Optional[str], Optional[str]]:
    """Run fzf.  Return (key, selected_line), or (None, None) on cancel."""
    if not shutil.which("fzf"):
        raise FzfError("未找到 fzf，请先安装：sudo apt install fzf")

    args = [
        "fzf",
        # 100% makes fzf use the alternate screen; every relaunch then flashes
        # back to the original terminal.  A slightly smaller inline window
        # redraws in place instead.
        "--height=95%",
        "--layout=reverse",
        "--cycle",
        "--no-multi",
        "--ansi",
        "--sync",
        "--ignore-case",
        "--delimiter=\\t",
        "--with-nth=2",
        "--header={0}".format(header),
        "--header-first",
        "--prompt={0}".format(prompt),
        "--pointer=▶",
        "--info=inline",
        "--tiebreak=index",
        # fzf's pos() is 1-based.  With --sync the start event positions the
        # cursor after the candidate list has been loaded.
        "--bind=start:pos({0})".format(max(0, start_index) + 1),
    ]
    if expect_keys:
        args.append("--expect={0}".format(",".join(expect_keys)))
        # --expect alone is unreliable for left/right while a query is being
        # edited: fzf may keep the key for query cursor movement.  Force the
        # key to complete fzf with a sentinel line plus the current item.
        args.append("--bind=left:print({0})+accept".format(LEFT_MARK))
        args.append("--bind=right:print({0})+accept".format(RIGHT_MARK))

    payload = "\n".join(lines)
    if payload:
        payload += "\n"

    try:
        completed = subprocess.run(
            args,
            input=payload,
            text=True,
            stdout=subprocess.PIPE,
        )
    except OSError as exc:
        raise FzfError("无法启动 fzf：{0}".format(exc))

    if completed.returncode not in (0, 1, 130):
        raise FzfError("fzf 异常退出（代码 {0}）".format(completed.returncode))

    output = completed.stdout.splitlines()
    if not output:
        # Real abort (Esc/Ctrl+C) produces no payload.  fzf exit code 1 with a
        # sentinel payload is a left/right press with a zero-match query and
        # must NOT be mistaken for a cancel.
        return None, None

    if expect_keys:
        key = output[0].strip()
        rest = output[1:]
        if rest and rest[0].strip() in (LEFT_MARK, RIGHT_MARK):
            key = "left" if rest[0].strip() == LEFT_MARK else "right"
            selected = rest[1] if len(rest) > 1 else None
        else:
            selected = rest[0] if rest else None
    else:
        key = None
        selected = output[0]
    return key, selected


def _node_from_line(root: Node, line: Optional[str]) -> Optional[Node]:
    if not line:
        return None
    node_id = line.split("\t", 1)[0]
    return navigation.find_node(root, node_id)


def _nav_header(focus: Node, pick: bool, notice: str = "") -> str:
    location = "根目录" if focus.kind == "root" else focus.breadcrumb
    header = "位置: {0}  |  {1}".format(
        location, PICK_HEADER if pick else HEADER
    )
    if notice:
        header = "{0}  |  {1}".format(header, notice)
    return header


def _safe_action_text(text: str) -> str:
    # fzf actions are separated by '+' and arguments end at ')'.  Avoid both
    # characters inside the header argument.
    return text.replace(")", "）").replace("+", "＋").replace("\n", " ")


def _header_action(text: str) -> str:
    return "change-header({0})".format(_safe_action_text(text))


def _reload_action(list_path: Path, index: int, header: str) -> str:
    # pos() is 1-based; clear the query so it cannot filter the new view.
    return "clear-query+reload-sync(cat {0})+pos({1})+{2}".format(
        shlex.quote(str(list_path)),
        max(0, index) + 1,
        _header_action(header),
    )


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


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
    return state.cache_dir() / "tree-v{0}-{1}.pickle".format(
        TREE_CACHE_VERSION, md_hash
    )


def _load_cached_tree(md_hash: str) -> Optional[Node]:
    # Local, user-owned cache written by this program.  The hash in the filename
    # invalidates it whenever help.md changes.
    try:
        with _tree_cache_path(md_hash).open("rb") as handle:
            payload = pickle.load(handle)
    except (OSError, pickle.PickleError, EOFError, AttributeError, ValueError):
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


def _load_tree_by_hash(md_hash: str, md_path: Path) -> Optional[Node]:
    cached = _load_cached_tree(md_hash)
    if cached is not None:
        return cached
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return None
    root = parse_markdown(text)
    _save_cached_tree(md_hash, root)
    return root


def _write_list(path: Path, lines: Sequence[str]) -> None:
    _write_atomic(path, "\n".join(lines) + ("\n" if lines else ""))


def _write_result(path: Path, payload: dict) -> None:
    _write_atomic(path, json.dumps(payload, ensure_ascii=False) + "\n")


def _read_result(path: Path) -> Optional[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _clear_result(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _save(
    path: Path,
    root: Node,
    expanded: Set[str],
    cursor: Optional[str],
    md_hash: str,
    focus: Node,
) -> None:
    state.save_state(path, root, expanded, cursor, md_hash, focus)


def _search(
    root: Node,
    current: Optional[Node],
) -> Optional[Node]:
    entries = search.search_entries(root)
    if not entries:
        return None
    lines = [line for _node, line in entries]
    start = search.entry_index(current, entries) if current else 0
    _key, selected = _fzf(
        lines,
        header="搜索全部帮助内容 · Enter 定位 · Esc 返回",
        prompt="搜索> ",
        start_index=start,
        expect_keys=None,
    )
    return _node_from_line(root, selected)


def _render(console: "Console", node: Node) -> None:
    from . import renderer

    renderer.render_node(console, node)
    renderer.wait_for_enter(console)


def _run_navigation(
    root: Node,
    md_hash: str,
    shell_pid: object,
    console: Console,
    pick: bool,
) -> Optional[str]:
    path = state.state_path(shell_pid)
    expanded, cursor, focus = state.load_state(path, root, md_hash)
    cursor_node = navigation.find_node(root, cursor)
    if cursor_node is None:
        cursor_node = navigation.first_selectable(root, focus)
    notice = ""

    while True:
        visible, lines = _navigation_lines(root, expanded, focus)
        if not visible:
            # Defensive fallback for an empty/stale focus.
            focus = root
            visible, lines = _navigation_lines(root, expanded, focus)
            if not visible:
                return None

        header = _nav_header(focus, pick, notice)

        key, selected = _fzf(
            lines,
            header=header,
            prompt="help> " if not pick else "选择命令> ",
            start_index=navigation.visible_index(visible, cursor_node),
            expect_keys=NAV_KEYS,
        )

        if key is None and selected is None:
            _save(path, root, expanded, cursor_node.id if cursor_node else None, md_hash, focus)
            return None

        if key == "esc":
            # Without making Esc an expected key, fzf would abort and we would
            # lose the item currently highlighted.  Save it for next launch.
            esc_node = _node_from_line(root, selected) or cursor_node
            _save(
                path,
                root,
                expanded,
                esc_node.id if esc_node else None,
                md_hash,
                focus,
            )
            return None

        # Enter on a zero-match query produces an empty key and no selection.
        # Left/right still carry a sentinel and should operate on the cursor.
        if selected is None and key not in ("left", "right", "ctrl-r", "ctrl-s"):
            notice = ""
            _save(path, root, expanded, cursor_node.id if cursor_node else None, md_hash, focus)
            continue

        node = _node_from_line(root, selected) or cursor_node
        if node is None:
            _save(path, root, expanded, cursor_node.id if cursor_node else None, md_hash, focus)
            return None

        notice = ""

        if key == "":  # Enter
            if node.kind in ("category", "section", "group") and node.children:
                # Enter drills into the node: only its children are shown.
                # Right, by contrast, expands in the current view.
                focus = node
                expanded.clear()
                cursor_node = node.children[0]
                notice = "已进入：{0}".format(node.title)
            elif node.kind == "entry":
                if pick:
                    if node.command:
                        _save(path, root, expanded, node.id, md_hash, focus)
                        return node.command
                    notice = "该条目没有可插入命令"
                elif node.command:
                    # A normal `help` process cannot modify the parent shell's
                    # Readline buffer.  Do not open a pointless detail page;
                    # point the user at the Ctrl+G picker instead.
                    notice = "命令条目：按 Ctrl+G 插入，Ctrl+O 阅读"
                else:
                    _render(console, node)
                cursor_node = node
            elif pick:
                # Pick mode selects commands only.  A container with no child
                # entries (e.g. a config-only group) must not trap the user in
                # a reading page.
                notice = "该节点没有可插入命令；Ctrl+O 阅读"
                cursor_node = node
            else:
                _render(console, node)
                cursor_node = node

        elif key == "right":
            if node.kind in ("category", "section"):
                navigation.expand(node, expanded)
            cursor_node = node

        elif key == "left":
            if not navigation.collapse(node, expanded):
                if focus.kind != "root":
                    old_focus = focus
                    focus = navigation.focus_parent(focus, root)
                    cursor_node = old_focus
                    notice = "已返回：{0}".format(
                        "根目录" if focus.kind == "root" else focus.title
                    )
                else:
                    cursor_node = node
            else:
                cursor_node = node

        elif key == "ctrl-o":
            _render(console, node)
            cursor_node = node

        elif key == "ctrl-r":
            focus = root
            expanded.clear()
            cursor_node = navigation.first_selectable(root, focus)
            notice = "已返回根目录"

        elif key == "ctrl-s":
            found = _search(root, node)
            if found is not None:
                focus = found.parent if found.parent is not None else root
                if focus.kind == "root":
                    focus = root
                expanded.clear()
                cursor_node = found
                notice = "已定位：{0}".format(found.breadcrumb)
            else:
                cursor_node = node

        else:
            cursor_node = node

        _save(path, root, expanded, cursor_node.id if cursor_node else None, md_hash, focus)


def _helper_client(action: str, port: int, token: str) -> str:
    # fzf runs transform() commands with --with-shell ("/bin/bash -c").
    # /dev/tcp is a Bash builtin, so no per-key Python process is started.
    template = (
        "exec 3<>/dev/tcp/127.0.0.1/{port} 2>/dev/null || "
        "{{ printf 'change-header(helper 不可用)\\n'; exit 0; }}; "
        "printf '%s\\t%s\\t%s\\n' {action} {{1}} {token} >&3; "
        "IFS= read -r -t 3 -u 3 reply || reply='change-header(helper 超时)'; "
        "printf '%s\\n' \"$reply\"; exec 3<&-"
    )
    return template.format(port=port, action=action, token=token)


def _single_process_args(
    header: str,
    pick: bool,
    port: int,
    token: str,
    start_index: int,
) -> List[str]:
    args = [
        "fzf",
        "--height=95%",
        "--layout=reverse",
        "--cycle",
        "--no-multi",
        "--ansi",
        "--sync",
        "--ignore-case",
        "--with-shell=/bin/bash -c",
        "--delimiter=\\t",
        "--with-nth=2",
        "--header={0}".format(header),
        "--header-first",
        "--prompt={0}".format("选择命令> " if pick else "help> "),
        "--pointer=▶",
        "--info=inline",
        "--tiebreak=index",
        "--bind=start:pos({0})".format(max(0, start_index) + 1),
    ]
    bindings = [
        ("right", "right"),
        ("left", "left"),
        ("enter", "enter"),
        ("ctrl-o", "ctrl-o"),
        ("ctrl-s", "ctrl-s"),
        ("ctrl-r", "ctrl-r"),
        ("esc", "esc"),
    ]
    for key, action in bindings:
        args.append(
            "--bind={0}:transform({1})".format(
                key, _helper_client(action, port, token)
            )
        )
    # Keep a direct escape hatch even if the helper/socket dies.
    args.append("--bind=ctrl-c:abort")
    return args


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def _start_helper(
    md_path: Path,
    md_hash: str,
    shell_pid: object,
    pick: bool,
) -> Tuple[subprocess.Popen, int, str]:
    port = _free_port()
    token = secrets.token_hex(16)
    script = Path(__file__).resolve().parent.parent / "help.py"
    args = [
        sys.executable,
        str(script),
        "--serve",
        "--port",
        str(port),
        "--token",
        token,
        "--md",
        str(md_path),
        "--md-hash",
        md_hash,
        "--shell-pid",
        str(shell_pid),
        "--parent-pid",
        str(os.getpid()),
    ]
    if pick:
        args.append("--pick")
    try:
        proc = subprocess.Popen(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise FzfError("无法启动常驻 helper：{0}".format(exc))

    deadline = time.time() + 5.0
    while time.time() < deadline:
        if proc.poll() is not None:
            raise FzfError("常驻 helper 启动失败")
        try:
            conn = socket.create_connection(("127.0.0.1", port), timeout=0.1)
            conn.close()
            return proc, port, token
        except OSError:
            time.sleep(0.02)
    proc.terminate()
    raise FzfError("常驻 helper 启动超时")


def _stop_helper(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=1.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass


def _serve_helper(args: argparse.Namespace, md_path: Path) -> int:
    """Run the session-scoped socket server used by fzf transform()."""
    md_hash = args.md_hash
    if not md_hash:
        try:
            text = md_path.read_text(encoding="utf-8")
        except OSError as exc:
            print("无法读取帮助文件：{0}".format(exc), file=sys.stderr)
            return 1
        md_hash = hashlib.sha1(text.encode("utf-8")).hexdigest()
    root = _load_tree_by_hash(md_hash, md_path)
    if root is None or not root.children:
        print("helper 无法加载帮助内容", file=sys.stderr)
        return 1

    port = int(args.port or 0)
    token = args.token or ""
    shell_pid = args.shell_pid if args.shell_pid else os.getppid()
    parent_pid = args.parent_pid if args.parent_pid else os.getppid()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        server.bind(("127.0.0.1", port))
        server.listen(16)
        server.settimeout(2.0)
        while True:
            if os.getppid() != parent_pid:
                break
            try:
                conn, _addr = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(2.0)
                data = b""
                try:
                    while b"\n" not in data and len(data) < 8192:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                except OSError:
                    continue
                line = data.split(b"\n", 1)[0].decode("utf-8", "replace")
                parts = line.split("\t")
                if len(parts) != 3 or parts[2] != token:
                    response = "abort"
                else:
                    try:
                        response = _handle_fzf_action(
                            root,
                            md_hash,
                            shell_pid,
                            args.pick,
                            parts[0],
                            parts[1],
                        )
                    except Exception as exc:  # keep the server alive
                        print("helper action 失败：{0}".format(exc), file=sys.stderr)
                        response = _header_action("helper 内部错误")
                try:
                    conn.sendall((response + "\n").encode("utf-8"))
                except OSError:
                    pass
    finally:
        server.close()
    return 0


def _handle_fzf_action(
    root: Node,
    md_hash: str,
    shell_pid: object,
    pick: bool,
    action: str,
    node_id: Optional[str],
) -> str:
    """Compute and return one fzf action string for a key press."""
    path = state.state_path(shell_pid)
    list_path = state.session_list_path(shell_pid)
    result_path = state.session_result_path(shell_pid)
    expanded, cursor, focus = state.load_state(path, root, md_hash)
    node = navigation.find_node(root, node_id) or navigation.find_node(root, cursor)
    if node is None:
        node = navigation.first_selectable(root, focus)

    if node is None:
        return _header_action(_nav_header(focus, pick, "没有可用条目"))

    if action == "enter" and not (node_id or "").strip():
        # Zero-match query: there is no highlighted item to enter.
        return _header_action(
            _nav_header(focus, pick, "没有匹配项；按 ← 清除搜索")
        )

    def save(cursor_node: Optional[Node]) -> None:
        state.save_state(
            path,
            root,
            expanded,
            cursor_node.id if cursor_node else None,
            md_hash,
            focus,
        )

    def reload(cursor_node: Optional[Node], notice: str = "") -> str:
        nonlocal focus
        visible, lines = _navigation_lines(root, expanded, focus)
        if not visible:
            focus = root
            visible, lines = _navigation_lines(root, expanded, focus)
        cursor_node = cursor_node or navigation.first_selectable(root, focus)
        save(cursor_node)
        _write_list(list_path, lines)
        index = navigation.visible_index(visible, cursor_node)
        return _reload_action(list_path, index, _nav_header(focus, pick, notice))

    def finish(result: dict, action_string: str) -> str:
        _write_result(result_path, result)
        return action_string

    notice = ""

    if action == "esc":
        save(node)
        return finish({"action": "quit"}, "abort")

    if action == "enter":
        if node.kind in ("category", "section", "group") and node.children:
            focus = node
            expanded.clear()
            return reload(node.children[0], "已进入：{0}".format(node.title))
        if node.kind == "entry" and pick:
            if node.command:
                save(node)
                return finish(
                    {"action": "pick", "command": node.command}, "accept"
                )
            notice = "该条目没有可插入命令"
        elif node.kind == "entry" and not node.command:
            save(node)
            return finish({"action": "read", "node": node.id}, "abort")
        elif node.kind == "entry":
            notice = "命令条目：按 Ctrl+G 插入，Ctrl+O 阅读"
        elif pick:
            notice = "该节点没有可插入命令；Ctrl+O 阅读"
        else:
            save(node)
            return finish({"action": "read", "node": node.id}, "abort")
        save(node)
        return _header_action(_nav_header(focus, pick, notice))

    if action == "right":
        if node.kind in ("category", "section"):
            navigation.expand(node, expanded)
        return reload(node)

    if action == "left":
        if not navigation.collapse(node, expanded):
            if focus.kind != "root":
                old_focus = focus
                focus = navigation.focus_parent(focus, root)
                notice = "已返回：{0}".format(
                    "根目录" if focus.kind == "root" else focus.title
                )
                return reload(old_focus, notice)
        return reload(node)

    if action == "ctrl-r":
        focus = root
        expanded.clear()
        return reload(navigation.first_selectable(root, focus), "已返回根目录")

    if action == "ctrl-o":
        save(node)
        return finish({"action": "read", "node": node.id}, "abort")

    if action == "ctrl-s":
        save(node)
        return finish({"action": "search", "node": node.id}, "abort")

    return _header_action(_nav_header(focus, pick, "未知操作"))


def _run_navigation_reload(
    root: Node,
    md_hash: str,
    shell_pid: object,
    console: Console,
    pick: bool,
    md_path: Path,
) -> Optional[str]:
    """Single-process fzf loop for fzf >= 0.45 (transform + reload-sync)."""
    path = state.state_path(shell_pid)
    result_path = state.session_result_path(shell_pid)
    helper_proc, port, token = _start_helper(
        md_path, md_hash, shell_pid, pick
    )

    try:
        while True:
            _clear_result(result_path)
            expanded, cursor, focus = state.load_state(path, root, md_hash)
            cursor_node = navigation.find_node(root, cursor)
            if cursor_node is None:
                cursor_node = navigation.first_selectable(root, focus)
            visible, lines = _navigation_lines(root, expanded, focus)
            if not visible:
                focus = root
                visible, lines = _navigation_lines(root, expanded, focus)
                if not visible:
                    return None

            start_index = navigation.visible_index(visible, cursor_node)
            header = _nav_header(focus, pick)
            args = _single_process_args(
                header, pick, port, token, start_index
            )
            payload = "\n".join(lines) + "\n"
            try:
                completed = subprocess.run(
                    args, input=payload, text=True, stdout=subprocess.PIPE
                )
            except OSError as exc:
                raise FzfError("无法启动 fzf：{0}".format(exc))

            result = _read_result(result_path)
            if result is None:
                if completed.returncode in (0, 1, 130):
                    return None
                raise FzfError(
                    "fzf 异常退出（代码 {0}）".format(completed.returncode)
                )

            action = result.get("action")
            if action == "quit":
                return None
            if action == "pick":
                return result.get("command")
            if action == "read":
                node = navigation.find_node(root, str(result.get("node") or ""))
                if node is not None:
                    _render(console, node)
                continue
            if action == "search":
                current = navigation.find_node(root, str(result.get("node") or ""))
                found = _search(root, current)
                if found is not None:
                    expanded = set()
                    focus = found.parent if found.parent is not None else root
                    if focus.kind == "root":
                        focus = root
                    state.save_state(
                        path, root, expanded, found.id, md_hash, focus
                    )
                continue
            # Unknown payload: return to the loop with the current saved state.
            continue
    finally:
        _stop_helper(helper_proc)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="help",
        description="Linux 服务器交互式帮助工具（fzf + Rich）",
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
    parser.add_argument(
        "--legacy",
        action="store_true",
        help="强制使用“每次操作重启 fzf”的兼容模式",
    )
    parser.add_argument(
        "--fzf-action",
        choices=FZF_ACTION_KEYS,
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--node", default="", help=argparse.SUPPRESS)
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--port", type=int, default=0, help=argparse.SUPPRESS)
    parser.add_argument("--token", default="", help=argparse.SUPPRESS)
    parser.add_argument("--md-hash", default="", help=argparse.SUPPRESS)
    parser.add_argument("--parent-pid", type=int, default=0, help=argparse.SUPPRESS)
    return parser


def _resolve_md(args: argparse.Namespace) -> Path:
    if args.md:
        return Path(args.md).expanduser()
    env_path = os.environ.get("SERVER_HELP_MD")
    if env_path:
        return Path(env_path).expanduser()
    return Path(__file__).resolve().parent.parent / "help.md"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    shell_pid = args.shell_pid if args.shell_pid else os.getppid()
    md_path = _resolve_md(args)

    if args.reset:
        removed = state.reset_state(shell_pid)
        if removed:
            print("已重置浏览状态：{0}".format(state.state_path(shell_pid)))
        else:
            print("没有找到浏览状态：{0}".format(state.state_path(shell_pid)))
        return 0

    if args.serve:
        return _serve_helper(args, md_path)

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

    if args.fzf_action:
        sys.stdout.write(
            _handle_fzf_action(
                root,
                md_hash,
                shell_pid,
                args.pick,
                args.fzf_action,
                args.node,
            )
            + "\n"
        )
        return 0

    # Import Rich here, not at module import time: helper mode never needs it.
    from rich.console import Console

    # In --pick mode every UI/diagnostic must stay off stdout.
    console = Console(file=sys.stderr if args.pick else sys.stdout)
    version = _fzf_version()
    use_single = not args.legacy and _supports_single_process(version)

    try:
        if use_single:
            try:
                command = _run_navigation_reload(
                    root=root,
                    md_hash=md_hash,
                    shell_pid=shell_pid,
                    console=console,
                    pick=args.pick,
                    md_path=md_path,
                )
            except FzfError as exc:
                # A version may advertise transform() but still fail in an
                # unusual build/terminal.  Keep the tool usable.
                print(
                    "单进程 fzf 模式失败，回退到兼容模式：{0}".format(exc),
                    file=sys.stderr,
                )
                command = _run_navigation(
                    root=root,
                    md_hash=md_hash,
                    shell_pid=shell_pid,
                    console=console,
                    pick=args.pick,
                )
        else:
            command = _run_navigation(
                root=root,
                md_hash=md_hash,
                shell_pid=shell_pid,
                console=console,
                pick=args.pick,
            )
    except FzfError as exc:
        print(str(exc), file=sys.stderr)
        return 127
    except KeyboardInterrupt:
        return 130

    if args.pick and command:
        sys.stdout.write(command + "\n")
    return 0
