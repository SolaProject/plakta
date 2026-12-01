"""Curses-based tree TUI.

The entire Markdown tree lives in memory for the lifetime of the process.  Keys
update the in-memory focus/expansion/cursor and redraw immediately; there is no
fzf process, per-key helper, or re-reading of help.md.

Reading a help body temporarily leaves curses so Rich can print into the normal
terminal (native mouse selection/copy) and then restores the curses screen.
"""

from __future__ import annotations

import curses
import locale
import os
import sys
from typing import Callable, List, Optional, Tuple

from . import navigation, search, state
from .parser import Node

HEADER = "Enter 进入/阅读  ←/→ 折叠/展开  Backspace 上级  Ctrl+O 全文  Ctrl+S 搜索  Ctrl+R 根  Esc 退出"
SEARCH_HEADER = "Enter 定位  ↑/↓ 选择  Backspace 删除  Ctrl+U 清空  Esc 返回"


class Tui:
    def __init__(
        self,
        root: Node,
        state_path,
        md_hash: str,
        pick: bool,
        on_read: Callable[[Node], None],
    ):
        self.root = root
        self.state_path = state_path
        self.md_hash = md_hash
        self.pick = pick
        self.on_read = on_read

        expanded, cursor, focus = state.load_state(state_path, root, md_hash)
        self.expanded = expanded
        self.focus = focus
        self.cursor_id = cursor
        self.mode = "nav"
        self.query = ""
        self.results: List[Tuple[Node, str]] = []
        self.result_index = 0
        self.offset = 0
        self.notice = ""
        self.quit = False
        self.stdscr = None
        # Fallbacks for terminals without 256-color support.
        self.selected_attr = curses.A_REVERSE
        self.accent_attr = curses.A_REVERSE | curses.A_BOLD

    # ---------------------------------------------------------------- lifecycle

    def _redirect_tty(self):
        """Point stdin/stdout at /dev/tty while curses is active.

        In --pick mode stdout is a command-substitution pipe; curses must draw
        on the real terminal instead.  stderr is left alone so Rich reading
        pages still go where the caller expects.
        """
        try:
            tty_fd = os.open("/dev/tty", os.O_RDWR)
        except OSError:
            return None
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            saved = (os.dup(0), os.dup(1))
            os.dup2(tty_fd, 0)
            os.dup2(tty_fd, 1)
            return saved
        except OSError:
            return None
        finally:
            os.close(tty_fd)

    def _restore_tty(self, saved) -> None:
        if not saved:
            return
        try:
            sys.stdout.flush()
            sys.stderr.flush()
            os.dup2(saved[0], 0)
            os.dup2(saved[1], 1)
        finally:
            for fd in saved:
                try:
                    os.close(fd)
                except OSError:
                    pass

    def run(self) -> Optional[str]:
        locale.setlocale(locale.LC_ALL, "")
        saved_fds = self._redirect_tty()
        try:
            self.stdscr = curses.initscr()
            try:
                curses.noecho()
                curses.raw()
                self.stdscr.keypad(True)
                try:
                    curses.curs_set(0)
                except curses.error:
                    pass
                try:
                    curses.set_escdelay(25)
                except (AttributeError, curses.error):
                    pass
                self._init_colors()
                while True:
                    self.draw()
                    try:
                        key = self.stdscr.get_wch()
                    except KeyboardInterrupt:
                        self._save()
                        self.quit = True
                        return None
                    except curses.error:
                        continue
                    result = self.handle(key)
                    if result is not None:
                        return result
                    if self.quit:
                        return None
            finally:
                self._close()
        finally:
            self._restore_tty(saved_fds)

    def _close(self) -> None:
        try:
            curses.noraw()
            curses.echo()
        except curses.error:
            pass
        try:
            curses.endwin()
        except curses.error:
            pass

    def _init_colors(self) -> None:
        if not curses.has_colors():
            return
        try:
            curses.start_color()
            curses.use_default_colors()
        except curses.error:
            return
        if curses.COLORS >= 256:
            # xterm 256 palette: 236 is exactly #303030.  #d79921 has no exact
            # entry; 172 (#d78700) is the closest orange/yellow.
            try:
                curses.init_pair(1, -1, 236)   # selected text, #303030 bg
                curses.init_pair(2, 172, 236)  # accent block on same bg
                self.selected_attr = curses.color_pair(1)
                self.accent_attr = curses.color_pair(2)
                return
            except curses.error:
                pass
        try:
            curses.init_pair(2, curses.COLOR_YELLOW, -1)
            self.accent_attr = curses.color_pair(2) | curses.A_REVERSE | curses.A_BOLD
        except curses.error:
            pass

    # ---------------------------------------------------------------- drawing

    def _safe(self, y: int, x: int, text: str, attr: int = 0) -> None:
        height, width = self.stdscr.getmaxyx()
        if y < 0 or y >= height or x >= width:
            return
        try:
            self.stdscr.addnstr(y, x, text, max(1, width - x - 1), attr)
        except curses.error:
            pass

    def _draw_row(self, y: int, text: str, selected: bool) -> None:
        height, width = self.stdscr.getmaxyx()
        if selected:
            # Fill the whole row with #303030, then put the accent block in the
            # reserved left gutter and the text on top of the same background.
            try:
                self.stdscr.addnstr(
                    y, 0, " " * max(1, width), max(1, width), self.selected_attr
                )
            except curses.error:
                pass
            self._safe(y, 0, "▍", self.accent_attr)
            self._safe(y, 1, text, self.selected_attr)
        else:
            self._safe(y, 1, text, 0)

    def _node_icon(self, node: Node) -> str:
        if node.kind in ("category", "section"):
            if not node.children:
                return "￭"
            return "▼" if node.id in self.expanded else "▶"
        if node.kind == "group":
            # Bold group labels are non-command items, even though their
            # entries are nested below them.
            return "￭"
        if node.kind == "entry" and node.command:
            return "$"
        return "￭"

    def _visible(self) -> List[Tuple[Node, int]]:
        return navigation.visible_nodes(self.root, self.expanded, self.focus)

    def _cursor_node(self) -> Optional[Node]:
        visible = self._visible()
        for node, _depth in visible:
            if node.id == self.cursor_id:
                return node
        return visible[0][0] if visible else None

    def _cursor_index(self) -> int:
        visible = self._visible()
        for index, (node, _depth) in enumerate(visible):
            if node.id == self.cursor_id:
                return index
        return 0

    def _body_bounds(self) -> Tuple[int, int]:
        height, _width = self.stdscr.getmaxyx()
        top = 2
        bottom = max(top + 1, height - 1)
        return top, bottom

    def _scroll(self, selected: int, total: int, top: int, bottom: int) -> None:
        rows = max(1, bottom - top)
        if selected < self.offset:
            self.offset = selected
        elif selected >= self.offset + rows:
            self.offset = selected - rows + 1
        maximum = max(0, total - rows)
        self.offset = max(0, min(self.offset, maximum))

    def draw(self) -> None:
        self.stdscr.erase()
        height, width = self.stdscr.getmaxyx()
        if height < 4 or width < 20:
            self._safe(0, 0, "终端太小", curses.A_BOLD)
            self.stdscr.refresh()
            return

        if self.mode == "search":
            self._draw_search(height, width)
        else:
            self._draw_nav(height, width)
        self.stdscr.refresh()

    def _draw_nav(self, height: int, width: int) -> None:
        location = "根目录" if self.focus.kind == "root" else self.focus.breadcrumb
        self._safe(0, 0, "位置: " + location, curses.A_BOLD)
        self._safe(1, 0, HEADER, curses.A_DIM)

        visible = self._visible()
        top, bottom = self._body_bounds()
        selected = self._cursor_index()
        self._scroll(selected, len(visible), top, bottom)

        rows = bottom - top
        for row in range(rows):
            index = self.offset + row
            if index >= len(visible):
                break
            node, depth = visible[index]
            text = "  " * depth + self._node_icon(node) + " " + node.title
            self._draw_row(top + row, text, index == selected)

        footer = self.notice or "{0} 项 · 位置 {1}".format(
            len(visible), selected + 1
        )
        self._safe(height - 1, 0, footer, curses.A_DIM)

    def _draw_search(self, height: int, width: int) -> None:
        query_text = "搜索: " + self.query + "▏"
        self._safe(0, 0, query_text, curses.A_BOLD)
        self._safe(1, 0, SEARCH_HEADER, curses.A_DIM)

        top, bottom = self._body_bounds()
        self._scroll(self.result_index, len(self.results), top, bottom)
        rows = bottom - top
        for row in range(rows):
            index = self.offset + row
            if index >= len(self.results):
                break
            node, breadcrumb = self.results[index]
            self._draw_row(
                top + row, breadcrumb, index == self.result_index
            )

        footer = "{0} 条结果".format(len(self.results))
        if self.notice:
            footer = footer + " · " + self.notice
        self._safe(height - 1, 0, footer, curses.A_DIM)

    # ---------------------------------------------------------------- keys

    def handle(self, key) -> Optional[str]:
        if key == curses.KEY_RESIZE:
            self.offset = 0
            return None
        if key == "\x03":  # Ctrl+C
            self._save()
            self.quit = True
            return None
        if self.mode == "search":
            return self._handle_search(key)
        return self._handle_nav(key)

    def _is_enter(self, key) -> bool:
        return key in (curses.KEY_ENTER, "\n", "\r")

    def _handle_nav(self, key) -> Optional[str]:
        if key == curses.KEY_UP:
            self._move(-1)
        elif key == curses.KEY_DOWN:
            self._move(1)
        elif key == curses.KEY_LEFT:
            self._left()
        elif key == curses.KEY_RIGHT:
            self._right()
        elif key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
            self._back()
        elif self._is_enter(key):
            return self._enter()
        elif key == "\x1b":
            self._save()
            self.quit = True
        elif key == "\x13":  # Ctrl+S
            self._start_search()
        elif key == "\x12":  # Ctrl+R
            self._root()
        elif key == "\x0f":  # Ctrl+O
            self._read_current()
        return None

    def _handle_search(self, key) -> Optional[str]:
        if key == curses.KEY_UP:
            self._search_move(-1)
        elif key == curses.KEY_DOWN:
            self._search_move(1)
        elif self._is_enter(key):
            self._search_select()
        elif key == "\x1b":
            self.mode = "nav"
            self.notice = "已返回导航"
        elif key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
            if self.query:
                self.query = self.query[:-1]
                self._update_search()
        elif key == "\x15":  # Ctrl+U
            self.query = ""
            self._update_search()
        elif key == "\x0f":
            if self.results:
                self._read_node(self.results[self.result_index][0])
        elif isinstance(key, str) and key.isprintable():
            self.query += key
            self._update_search()
        return None

    def _move(self, delta: int) -> None:
        visible = self._visible()
        if not visible:
            return
        index = self._cursor_index()
        index = max(0, min(len(visible) - 1, index + delta))
        self.cursor_id = visible[index][0].id
        self.notice = ""

    def _search_move(self, delta: int) -> None:
        if not self.results:
            return
        self.result_index = max(
            0, min(len(self.results) - 1, self.result_index + delta)
        )
        self.notice = ""

    # ---------------------------------------------------------------- actions

    def _save(self) -> None:
        state.save_state(
            self.state_path,
            self.root,
            self.expanded,
            self.cursor_id,
            self.md_hash,
            self.focus,
        )

    def _enter(self) -> Optional[str]:
        node = self._cursor_node()
        if node is None:
            return None
        if node.kind in ("category", "section", "group") and node.children:
            self.focus = node
            self.expanded.clear()
            self.cursor_id = node.children[0].id
            self.notice = "已进入：{0}".format(node.title)
            self._save()
            return None
        if node.kind == "entry":
            if self.pick:
                if node.command:
                    self._save()
                    return node.command
                self.notice = "该条目没有可插入命令"
            else:
                # Browse mode: Enter shows the full content for every entry,
                # including command entries.  Ctrl+G is still the insert path.
                self._read_node(node)
        elif self.pick:
            self.notice = "该节点没有可插入命令；Ctrl+O 阅读"
        else:
            self._read_node(node)
        self._save()
        return None

    def _right(self) -> None:
        node = self._cursor_node()
        if node is None:
            return
        if node.kind in ("category", "section"):
            navigation.expand(node, self.expanded)
        self.notice = ""
        self._save()

    def _left(self) -> None:
        node = self._cursor_node()
        if node is None:
            return
        if not navigation.collapse(node, self.expanded):
            if self.focus.kind != "root":
                old_focus = self.focus
                self.focus = navigation.focus_parent(self.focus, self.root)
                self.cursor_id = old_focus.id
                self.notice = "已返回：{0}".format(
                    "根目录"
                    if self.focus.kind == "root"
                    else self.focus.title
                )
        self._save()

    def _back(self) -> None:
        if self.focus.kind == "root":
            self.notice = "已在根目录"
            return
        old_focus = self.focus
        self.focus = navigation.focus_parent(self.focus, self.root)
        self.cursor_id = old_focus.id
        self.notice = "已返回：{0}".format(
            "根目录" if self.focus.kind == "root" else self.focus.title
        )
        self._save()

    def _root(self) -> None:
        self.focus = self.root
        self.expanded.clear()
        first = navigation.first_selectable(self.root, self.focus)
        self.cursor_id = first.id if first else None
        self.notice = "已返回根目录"
        self._save()

    def _read_current(self) -> None:
        node = self._cursor_node()
        if node is not None:
            self._read_node(node)

    def _read_node(self, node: Node) -> None:
        self._save()
        try:
            curses.def_prog_mode()
            curses.endwin()
            self.on_read(node)
        finally:
            try:
                curses.reset_prog_mode()
            except curses.error:
                pass
            if self.stdscr is not None:
                self.stdscr.clear()

    def _start_search(self) -> None:
        self.mode = "search"
        self.query = ""
        self.notice = ""
        self._update_search()

    def _update_search(self) -> None:
        self.results = search.search_nodes(self.root, self.query)
        self.result_index = 0
        self.offset = 0
        self.notice = ""

    def _search_select(self) -> None:
        if not self.results:
            return
        node = self.results[self.result_index][0]
        parent = node.parent
        self.focus = parent if parent is not None else self.root
        if self.focus.kind == "root":
            self.focus = self.root
        self.expanded.clear()
        self.cursor_id = node.id
        self.mode = "nav"
        self.notice = "已定位：{0}".format(node.breadcrumb)
        self._save()


def run(
    root: Node,
    state_path,
    md_hash: str,
    pick: bool,
    on_read: Callable[[Node], None],
) -> Optional[str]:
    return Tui(root, state_path, md_hash, pick, on_read).run()
