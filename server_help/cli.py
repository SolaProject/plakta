"""Command-line entry point for the in-memory curses help browser."""

from __future__ import annotations

import argparse
import hashlib
import os
import pickle
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Optional, Sequence

if TYPE_CHECKING:
    from rich.console import Console

from . import state, tui
from .parser import Node, parse_markdown

TREE_CACHE_VERSION = 1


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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="help",
        description="Linux 服务器交互式帮助工具（curses + Rich）",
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

    md_hash = hashlib.sha1(text.encode("utf-8")).hexdigest()
    root = _load_tree(md_path, text, md_hash)
    if not root.children:
        print("帮助文件没有可导航的 ## / ### 标题：{0}".format(md_path), file=sys.stderr)
        return 1

    # Import Rich only for the reading view; the navigation loop is plain curses.
    from rich.console import Console

    console = Console(file=sys.stderr if args.pick else sys.stdout)

    def on_read(node: Node) -> None:
        from . import renderer

        renderer.render_node(console, node)
        renderer.wait_for_enter(console)

    try:
        command = tui.run(
            root=root,
            state_path=state.state_path(shell_pid),
            md_hash=md_hash,
            pick=args.pick,
            on_read=on_read,
        )
    except KeyboardInterrupt:
        return 130

    if args.pick and command:
        sys.stdout.write(command + "\n")
    return 0
