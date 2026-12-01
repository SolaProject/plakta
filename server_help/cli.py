"""Command-line entry point and fzf interaction loop.

The v1 design deliberately relaunches fzf for each action.  Python owns the
tree, expansion state and cursor; fzf only displays the current list and
reports the chosen key/line.  This is much easier to reason about than a
single-window reload state machine.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Set, Tuple

from rich.console import Console

from . import navigation, renderer, search, state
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


class FzfError(RuntimeError):
    pass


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


def _render(console: Console, node: Node) -> None:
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

        location = "根目录" if focus.kind == "root" else focus.breadcrumb
        header = "位置: {0}  |  {1}".format(
            location, PICK_HEADER if pick else HEADER
        )
        if notice:
            header = "{0}  |  {1}".format(header, notice)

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

    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError as exc:
        print("无法读取帮助文件 {0}：{1}".format(md_path, exc), file=sys.stderr)
        return 1

    root = parse_markdown(text)
    if not root.children:
        print("帮助文件没有可导航的 ## / ### 标题：{0}".format(md_path), file=sys.stderr)
        return 1

    md_hash = hashlib.sha1(text.encode("utf-8")).hexdigest()
    # In --pick mode every UI/diagnostic must stay off stdout.
    console = Console(file=sys.stderr if args.pick else sys.stdout)

    try:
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
