# AGENTS.md

`helpme` is a lightweight, SSH-friendly interactive help browser for a Linux
server. It is a **single-file** Python program (`help.py`) with PEP 723 inline
dependencies, run through `uv run --script`. It loads one or more Markdown
files and renders them in an in-memory **two-pane curses TUI**: a heading tree
on the left and a live Markdown rendering of the selected category on the right.
The command is `helpme` (not Bash's built-in `help`). Pressing Enter on a command
prints it to stdout; the Ctrl+G Readline widget captures that stdout and inserts
it into the shell input buffer.

## Target environment

- Runtime: Ubuntu 24.04 (Python 3.12 via uv, Bash 5), used over SSH/tmux.
- The dev machine is macOS; do not depend on Homebrew paths or macOS-only behavior.
- Program itself must not require root.
- Runtime deps are declared inline: `markdown-it-py`. No Rich, fzf, questionary, Textual, database, web server, or background daemon.
- No venv or requirements.txt is needed in production; uv manages the script environment.

## Layout

```text
help.py                 # single-file program + PEP 723 metadata
help.example.md         # built-in English example and default content source
help.example-zh-CN.md   # Simplified Chinese example document
README.md               # English README
README-zh-CN.md         # Simplified Chinese README
config.example.toml     # style + keybinding configuration example
shell/help.bash         # helpme function + Ctrl+G Readline widget
tests/                  # stdlib unittest suite
```

`help.py` contains the parser, navigation, fuzzy search, state, content
renderer, curses TUI, cache, and CLI. Keep it a single file; do not reintroduce
a Python package or per-key external helper.

## Non-negotiable behaviors

- Configured Markdown files are read at startup and re-read only after the
  explicit `e` editor flow; never re-read them on ordinary key presses.
- Parsing stays in memory. The optional pickle cache is only a startup speedup.
- Enter on a command writes **only** that command to stdout. All UI/diagnostics go to stderr; never execute the command.
- A normal `helpme` process cannot modify the parent shell's Readline buffer. Command insertion only works through Ctrl+G, whose widget captures stdout.
- Cancellation must leave the existing Readline buffer untouched.
- Inline code is not automatically executable; only marked entries produce commands.
- No fzf or per-key subprocess helper. Navigation is in-process and immediate.

## Document sources

`SERVER_HELP_FILES` is a colon-separated list of Markdown paths. Relative paths
resolve from the current working directory. Resolution order is:

1. `--md` (single file, retained for command-line overrides)
2. `SERVER_HELP_FILES` when it contains at least one non-empty path
3. bundled `help.example.md`

When `SERVER_HELP_FILES` is set, only those files load; the example is not
added. Missing, unreadable, or unparseable files are fatal and report an
explicit error instead of silently falling back.

`parse_markdown_documents()` parses each file independently and wraps its tree
in one top-level category. The wrapper title is the first `#` heading, or the
file stem when there is no `#`. This prevents same-named headings in different
files from merging and keeps every command bound to its original source node.
Files keep their internal `##`/`###` hierarchy and order. `parse_markdown()`
remains the single-document parser used by tests and by the multi-file wrapper.

## Runtime configuration

Styles and keybindings come from `~/.config/server-help/config.toml` or
`$XDG_CONFIG_HOME/server-help/config.toml`. A missing file means the built-in
defaults (the previous hard-coded appearance and keys). `config.example.toml`
in the repo documents every field. TOML is loaded with stdlib `tomllib` when
available and a small fallback parser on older Python test runners.

A top-level `language` field selects the UI language: `en` (default) or
`zh-CN`. Aliases such as `zh`, `zh-Hans`, and `en-US` normalize to those two;
unknown values fall back to English. It affects built-in UI labels, status
messages, and CLI help only, never user Markdown content. Keep user-facing
strings in `TRANSLATIONS` and access them through `translate()` / `Tui._t()`;
do not hard-code Chinese or English UI text in the TUI or CLI.

- Shared `[style]`: `accent_color`, `default_fg`, `default_bg`,
  `selected_fg`, `selected_bg`, `selection_marker`, `search_marker`,
  `focus_marker`, `unfocused_marker`.
- `[style.outline]`: `collapsed`, `expanded`, `leaf`, `ratio`, `min_width`.
- `[style.preview]`: `bullet`, `command`, `heading`, `code_gutter`,
  `quote_gutter`, `rule`, `inline_code_fg`, `command_bold`.
- Keep the dataclass model grouped (`StyleConfig.outline` /
  `StyleConfig.preview`) and the TOML layout grouped; do not reintroduce a
  flat `[style]` pile of pane-specific keys.
- Colors accept `#RRGGBB`, `#RGB`, a 0–255 palette index, or `default`.
  Convert hex/RGB to the nearest xterm palette entry; map to 16/8 colors when
  the terminal cannot do 256. `default_fg`/`default_bg` must drive the pair-0
  defaults via `curses.assume_default_colors`; selected fg/bg use their own
  pair.
- `style.outline.ratio` is clamped to 0.1–0.9 and `style.outline.min_width` to
  8–80. The layout must still leave room for the right pane on narrow
  terminals.
- Key fields live in `[keys]`: quit, search, edit, reset_outline, expand_all,
  collapse_all, toggle_mouse, toggle_pane, up, down, left, right, enter,
  backspace, page_up, page_down, home, end, clear_search.
- Normalize key names once (`esc`, `ctrl+s`, `pageup`, single characters) and
  compare against `key_token()` for both string control keys and curses integer
  constants. Invalid fields keep their defaults; malformed TOML reports to
  stderr and falls back to defaults without breaking the TUI.
- Header/footer/search hints should use the configured key names via
  `display_key_name()`, not hard-coded defaults. Render shortcut names in
  bold and descriptive labels in the dim style so the two are visually
  distinct (`Tui._hint_spans()`).

## Markdown conventions and command marking

| Syntax | Meaning |
|---|---|
| `#` | document top-level title (first one names the file's category) |
| `##` | top-level category inside a document |
| `###` | section |
| `**bold**` | optional group inside a section |
| `-` list item | help entry |
| inline code | command/param/path/keybinding (ambiguous) |
| fenced block | config, multi-line command, example |

A command entry must end with the HTML comment marker:

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
```

The command is the **last** `inline code` span in that item. The marker is
invisible in rendered content and stripped before rendering/searching.

## Navigation model

The UI is a persistent two-pane browser, not a focused drill-down:

- Left pane: only Markdown headings (`category` and `section`). Initial view
  expands each document wrapper so its `##` categories are visible; deeper
  `###` sections stay collapsed.
- Right pane: the full Markdown slice of the selected heading, rendered live.
  Moving the left cursor updates the right pane immediately; Enter is not
  required to view content.
- Left focus: Up/Down moves headings. Right follows strict priority: expand a
  collapsed heading; do nothing if already expanded; focus the right pane when
  the heading has no child headings. Left collapses (or returns to the parent
  when it cannot collapse); Enter only focuses the right pane (never expands or
  enters a child); Backspace selects the parent heading.
- Ctrl+A expands every heading that has heading children. Ctrl+E collapses all
  headings, leaving only top-level nodes. Both preserve the cursor when
  possible, otherwise move it to the nearest visible parent, and neither
  changes pane focus nor the right pane's command/scroll state. Their hints
  live in the top header, not the bottom status row.
- Ctrl+R resets the outline to `default_expanded()` (document wrappers open,
  showing `##` categories): it preserves pane focus and right-pane
  command/scroll state, and moves a hidden cursor to its nearest visible
  parent. It does not return to a fully collapsed root.
- Right focus: Up/Down moves only between output commands, Enter prints the
  selected command to stdout, Left/Backspace returns to the left pane.
  PageUp/PageDown/Home/End and the wheel change only the scroll offset.
- Switching focus to the right pane must not auto-scroll to the selected
  command. Keep the current preview position; the first Up/Down then reveals
  and moves the command selection.
- Tab switches focus. Ctrl+T toggles mouse capture so native terminal
  selection remains available. Esc exits.
- `e` in either pane edits the Markdown file that owns the current outline
  selection (left focus) or preview content (right focus). It never edits
  `help.example.md` by default or assumes the first configured file.
- Ctrl+S enters a lightweight search state in the bottom status bar. The scope
  is fixed when search starts: left focus searches all headings, right focus
  searches the current page's full rendered content. Results replace the
  searched pane's content; the other pane and the two-column layout stay
  visible.
- `selected_command` and `scroll_offset` are independent state. Moving commands
  auto-scrolls only to keep the selected command visible; scrolling never
  changes the selected command.
- `visible_nav_nodes(root, expanded)` is the left-pane list. Groups and entries
  are never shown in the left tree.
- Use `heading_ancestor()` / `expand_heading_path()` when restoring or locating
  a node so a saved or searched heading is visible.

## curses TUI details

- The TUI owns the whole navigation loop. Do not add a fzf process or an
  external per-key helper.
- Use `curses.raw()` and handle Ctrl+C as key `\x03`; this also makes Ctrl+S
  work instead of being terminal XOFF.
- **Critical:** stdout may be a command-substitution pipe (Ctrl+G). Curses must
  draw on `/dev/tty`. `Tui._redirect_tty()` dups `/dev/tty` over fds 0/1 until
  the TUI exits, then restores the originals before the command is printed. Do
  not remove this.
- The right pane is the only content view. There is no separate full-screen
  reading page and no `on_read` callback. Native copy is handled by `Ctrl+T`
  (toggle mouse capture) or by the automatic release on drag.
- Search is in-process and has two scopes. `search_headings()` fuzzy-matches
  heading titles for left-focus search and keeps the breadcrumb only for
  display. Right-focus search scans `self.content_lines` with case-insensitive
  substring matching, so it covers the full current page rather than only
  visible rows.
- Search must not be a separate page. Render the input in the bottom row,
  results in the searched pane, and keep the other pane visible. `Enter` jumps
  to a result; `Esc` restores the pre-search snapshot (cursor, expanded set,
  pane, command, scroll, left offset, notice). Search does not save state until
  a result is applied. Searching a command only selects it; it never inserts.
- `search_nodes()` remains a generic whole-tree fuzzy helper for tests/other
  callers; the TUI search uses the scope-specific functions above.
- Focus is shown by an accent-coloured border and a `●` title marker; the
  unfocused pane uses a dim border and `○`.
- Selected rows (left heading or right command) fill the full pane row with
  the configured `selected_bg` (default xterm 236 / `#303030`), draw the
  configured `selection_marker` (default `▍`) in `accent_color`, and keep all
  content text default foreground. Inline code/commands use the single
  configured accent colour. Do not reintroduce per-type colours. Terminals
  without 256 colors fall back to reverse video.
- Left icons: `▶` expandable/collapsed, `▼` expanded, `￭` leaf heading. Right
  pane: `$` output command, configured `bullet` (default `•`) for non-command
  entries, `│` code-block gutter, `▎` subheading marker.
- Mouse: `curses.mousemask(curses.ALL_MOUSE_EVENTS)`. Wheel up/down uses
  `BUTTON4_PRESSED` / `BUTTON5_PRESSED` plus their clicked variants; wheel
  events are accepted anywhere in the pane column. The left pane scrolls its
  own offset, the right pane scrolls content only. Any left click focuses the
  left pane; a click on a heading also selects it. Clicking the disclosure
  triangle or double-clicking a heading with children toggles its expansion.
  Any right click focuses the right pane; a click on a command also selects it,
  and a double-click on a command behaves exactly like Enter (returns the
  command for stdout/widget insertion). Ctrl+T releases mouse capture for
  native copy. SGR, urxvt 1015 and raw X10 mouse sequences are all
  parsed; `HELPME_DEBUG_INPUT=<path>` logs raw keys/mouse/escape sequences.
- Do not treat a lone `\x1b` from `get_wch()` as an immediate quit. Curses
  reports unrecognized SGR mouse, focus and bracketed-paste sequences as ESC.
  `_read_escape_sequence()` drains the tail; `_handle_escape()` parses SGR
  mouse events (wheel/click) and ignores unknown sequences. Click selection is
  deferred until release and cancelled by drag. Drag/motion is ignored and
  leaves mouse reporting enabled so wheel scrolling keeps working; use Ctrl+T
  for native copy. Only a genuinely solitary ESC exits.

## External editing

`e` must resolve the owning file through the node's document wrapper
(`is_document` + `source_path`), not by list order. `parse_markdown_documents()`
stores the absolute source path on each wrapper; helper functions
`document_node()`, `node_locator()` and `find_node_by_locator()` use that
metadata for edits and position restoration.

- Editor command: `$EDITOR` split with `shlex.split`; empty/unset falls back to
  `vim`. The document path is appended as the final argument. For Vim-family
  editors (`vim`, `vi`, `nvim`, `view`, etc.), insert `+<1-based source line>`
  before the path so the editor opens at the selected heading/command line.
  Other editors receive only the path.
- Before launching, save state, `curses.def_prog_mode()`, disable mouse, undo
  raw mode, and `curses.endwin()`. After the editor exits (including launch or
  nonzero-exit failures), always `curses.reset_prog_mode()`/reinitialize,
  restore raw/keypad/colors/mouse, clear and refresh. Never leave the terminal
  in curses mode or skip the resume path.
- After the editor exits, re-read all configured files, reparse with
  `parse_markdown_documents`, update `md_hash`, and rebuild the tree. Do not
  reuse the old parsed tree.
- Preserve pane focus, mapped expansion IDs, cursor, content node, selected
  command, scroll and left offset. Locate nodes by source path plus relative
  `(kind, title)` path. If a renamed heading no longer matches, fall back to
  that file's document wrapper (its top-level outline node).
- Editing never executes commands, formats Markdown, or closes the TUI. Errors
  are reported in `notice` and the old tree stays usable.

## Rendering gotchas

`clean_markdown()` must not use `\s` around the marker regex: it eats the
newline after each list item and merges the list. Use `[ \t]*` only.

The right pane is rendered from the selected node's Markdown slice by
`build_content_lines()`. It preserves headings, bold group labels, paragraphs,
list items, inline code, and fenced blocks. It also handles the GFM pieces that
are useful in a terminal: strikethrough, underlined links, image-alt
placeholders, ordered/nested lists, task-list checkboxes, and tables. It must
not become a second command-details data structure. Each rendered line may
carry only the id of the command entry it belongs to.

`_CONTENT_MD` is the parser for the right pane: CommonMark plus `table` and
`strikethrough`. Do not switch it to `gfm-like`; that preset enables linkify,
which requires an extra dependency. Tables are compact text grids when they
fit; in a narrow pane they fall back to a key/value layout so cells are not
truncated.

Map list-item tokens to entries by absolute source line
(`node.start + token.map[0]`), not by order, so nested or skipped list items
cannot shift command selection. Keep the `<!-- cmd -->` marker out of display
and search text. The selected command's full wrapped block is highlighted.

Inline code is rendered without backticks or a custom background. Non-command
inline code and fenced code blocks use `style.preview.inline_code_fg` (default
`#AAAAAA`). The last inline code span of a marked command entry is styled
`command_inline`: accent foreground plus the configured `command_bold` weight,
so it remains visibly both code and command. The command prefix `$` uses the
same `command_attr`/`selected_command_attr` as the command text, so
`command_bold` controls both together. Every other inline code span stays
`inline`. Do not add or recolor whitespace around inline code; the renderer must
not invent padding or change `Node.command`, Markdown source, or existing
spaces. On a selected row, use `selected_fg` for ordinary inline code and code
blocks, and keep the actual command accent plus configured bold. Preserve the
code/command distinction when changing `inline_spans()` or command-item
rendering.

`help.example.md` ends with a `Markdown 渲染测试` category that exercises these
elements. It is test content and can be removed without affecting the tool.

A category with no output commands is not an error: the right pane still shows
its content and PageUp/PageDown scroll it. Enter shows a notice.

## Cache and state

- State: `~/.cache/server-help/state-<shell-pid>.json`.
- Pass `$BASHPID` from the Bash widget; direct `helpme` falls back to `os.getppid()`.
- `STATE_VERSION` is 4 and persists `expanded`, `cursor`, `pane`, `command`,
  `scroll`, and `left_offset`. Older versions are ignored so upgrades start
  with document wrappers expanded.
- `default_expanded()` expands only file/document wrapper nodes (nodes created
  by `parse_markdown_documents`). Do not auto-expand content categories or
  sections; the outline should open at the second heading level.
- The saved cursor is always a heading. `command` is validated against the
  right pane's command list on load; a stale command falls back to the first
  visible command or None.
- Tree cache: `~/.cache/server-help/tree-v5-<sha1>.pickle`, keyed by the
  ordered document paths and contents. It stores the whole `Node` tree with
  pickle (local user-owned cache only). Corrupt/stale caches fall back to
  `parse_markdown_documents`.
- Bump `TREE_CACHE_VERSION` whenever the `Node` shape or merged tree semantics
  change.
- State writes are atomic and failures are ignored so a read-only home does not
  break the tool.
- `--reset` deletes only the current session's state.
- `prune_states()` runs on normal startup and removes only `state-<pid>.json`
  files whose owning shell PID is provably gone (`os.kill(pid, 0)`); it never
  deletes the current session's file, `state-default.json`, or non-PID names.
  Long-lived tmux/SSH shells keep their state even when idle, and pruning
  failures are silent.

## Bash widget trap

`$BASHPID` inside `cmd=$(... "$BASHPID")` expands to the command-substitution
subshell, not the interactive shell. Capture it first:

```bash
local pid=$BASHPID
cmd=$(helpme --shell-pid "$pid")
READLINE_LINE="$cmd"
READLINE_POINT=${#READLINE_LINE}
```

Register with `bind -x`; only modify `READLINE_LINE` when `$cmd` is non-empty.
Verified end-to-end on Bash 5. macOS system Bash 3.2 does not honor the
assignment, but that is not the target environment. Directly running
`helpme` prints the selected command when Enter is pressed.

`SERVER_HELP_HOME` is optional: if unset, `shell/help.bash` derives the repo
root from `BASH_SOURCE`, so `source /path/to/helpme/shell/help.bash` works
without installing to `/opt`. `SERVER_HELP_UV` can override the uv executable.
`bind` is registered only for interactive shells.

## Commands

```bash
uv run --script help.py                  # browse; Enter on a command prints it
uv run --script help.py --reset          # clear this session's state
uv run --script help.py --md other.md    # alternate single content file
SERVER_HELP_FILES=a.md:b.md uv run --script help.py
uv run --with markdown-it-py python -m unittest discover -s tests -v
```

`SERVER_HELP_FILES` selects one or more content files; `--md` remains as a
single-file override. The shebang
`#!/usr/bin/env -S uv run --script` allows `./help.py` when it is executable
and uv is in PATH. Tests are stdlib `unittest` and cover parser tree shape,
marker extraction, multi-file loading and title fallback, two-pane content
rendering, command/scroll independence, scoped directory/page search,
search-state restoration, state recovery, cache behavior, TUI actions, mouse
logic, and selected-command stdout purity.

## Initial content policy

`help.example.md` is the English default and covers Docker, Nginx (Linux + macOS), terminal, tmux, screen, and Git. `help.example-zh-CN.md` is its Simplified Chinese mirror. Preserve the corrections in both: `tmux kill-session` (not `kill-name`), a
`/bin/sh` fallback for bash-less containers, and an explicit destructive warning
for `docker system prune`. README language links must point to the matching
English and Chinese files.

## Manual verification

- `uv run --script help.py` opens with each document wrapper expanded to its
  `##` categories (deeper sections collapsed) and the right pane showing the
  selected heading's Markdown immediately. With no `SERVER_HELP_FILES`, the
  document wrapper is the example document's `#` title.
- `SERVER_HELP_FILES=a.md:b.md uv run --script help.py` shows two independent
  top-level categories, in the same order as the environment variable. A file
  without `#` uses its stem; a missing file prints an error and exits nonzero.
- Copy `config.example.toml` to `~/.config/server-help/config.toml`, change
  colors, preview markers (`style.preview.bullet`, `command`, `heading`,
  gutters), outline icons, search/focus markers, `style.outline.ratio`, and a
  key such as `edit`; verify the appearance/key work without restarting code
  changes. A missing config must reproduce the built-in look and keys exactly.
  Set `language = "zh-CN"` and confirm the UI labels/status messages switch to
  Chinese, then remove the field and confirm English is the default.
- Up/Down in the left pane changes the right pane without pressing Enter.
  Right expands a collapsed heading, is a no-op on an expanded heading, and
  focuses the right pane on a leaf heading. Left collapses/returns to the
  parent, Enter focuses the right pane without changing the outline, and
  Backspace returns to the parent. In the right pane, Left/Backspace returns
  focus to the outline.
- Ctrl+A expands all outline levels; Ctrl+E collapses to top-level nodes and
  moves a hidden cursor to its nearest visible parent. Ctrl+R restores the
  startup outline depth without changing pane focus or right-pane state.
- Press `e` on a category in one of several files and confirm `$EDITOR` opens
  that exact file at the category's source line (for Vim-family editors). Repeat
  from the right pane and confirm it opens at the selected command line.
  Save a new heading/command, exit, and verify the tree/preview reparse while
  focus, expansion, cursor, command and scroll are preserved where possible.
  Rename the selected heading and confirm the cursor falls back to that file's
  top-level wrapper. Unset `$EDITOR` and confirm `vim` is used; simulate a
  missing editor and confirm the TUI resumes with an error notice.
- Tab moves focus; the focused pane has an accent border and `●`. Right pane
  Up/Down skips notes/group labels and selects only `<!-- cmd -->` entries.
  PageUp/PageDown, Home/End and the wheel scroll without changing selection.
- Enter on a command prints it to stdout and exits. Ctrl+G captures that stdout
  and inserts it into Readline, but never executes it.
- Ctrl+S from the left pane searches headings only and shows full breadcrumb
  paths; from the right pane it searches the current page's full content and
  shows line/section hints. The input stays in the bottom bar, results replace
  only the searched pane, and Esc restores the exact pre-search state.
- Mouse: left wheel scrolls the outline, right wheel scrolls content. Any left
  click focuses the outline; any right click focuses the content; clicks on a
  heading/command also select it. Test over SSH + tmux with `set -g mouse on`.
- Ctrl+T disables mouse capture; verify terminal-native drag selection/copy in
  the right pane (Shift-drag if the terminal/tmux still claims the mouse).
- Selecting a page-search result keeps right focus and scrolls to the match;
  a matching command becomes selected but is not inserted. Selecting a
  directory result keeps left focus and jumps to the heading.
- Same SSH shell restores position after Esc; different shells stay independent.
- Esc leaves prior Readline input intact; Ctrl+G inserts but never executes.
