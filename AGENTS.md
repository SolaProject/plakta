# AGENTS.md

`plakta` is a lightweight, SSH-friendly interactive help browser for a Linux
server. It is a **single-file** Python program (`plakta.py`) with PEP 723 inline
dependencies, run through `uv run --script`. It loads one or more Markdown
files and renders them in an in-memory **two-pane curses TUI**: a heading tree
on the left and a live Markdown rendering of the selected category on the right.
The command is `plakta` (not Bash's built-in `help`). Pressing Enter on a command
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
plakta.py                 # single-file program + PEP 723 metadata
plakta.example.md         # built-in English example and default content source
plakta.example-zh-CN.md   # Simplified Chinese example document
README.md                 # English README
README-zh-CN.md           # Simplified Chinese README
LICENSE                   # GPL-3.0-or-later license text
config.example.toml       # style + keybinding configuration example
pyproject.toml            # packaging and `plakta` CLI entry point
install.sh                # POSIX per-user installer
update.sh                 # reinstall/update wrapper around install.sh
uninstall.sh              # POSIX per-user uninstaller
shell/plakta.bash         # Bash Ctrl+G Readline widget
shell/plakta.zsh          # Zsh Ctrl+G ZLE widget
tests/                    # stdlib unittest suite
```

`plakta.py` contains the parser, navigation, fuzzy search, state, content
renderer, curses TUI, cache, and CLI. Keep it a single file; do not reintroduce
a Python package or per-key external helper.

## Non-negotiable behaviors

- Configured Markdown files are read at startup and re-read only after the
  explicit `e` editor flow; never re-read them on ordinary key presses.
- Parsing stays in memory. The optional pickle cache is only a startup speedup.
- Enter on a command writes **only** that command to stdout. All UI/diagnostics go to stderr; never execute the command.
- A normal `plakta` process cannot modify the parent shell's Readline buffer. Command insertion only works through Ctrl+G, whose widget captures stdout.
- Cancellation must leave the existing Readline buffer untouched.
- Inline code is not automatically executable; only marked entries produce commands.
- No fzf or per-key subprocess helper. Navigation is in-process and immediate.

## Document sources

`PLAKTA_FILES` is a colon-separated list of Markdown paths. Relative paths
resolve from the current working directory. Resolution order is:

1. `--md` (single-file override; bypasses automatic discovery)
2. every non-empty path in `PLAKTA_FILES`, in order
3. `Path.cwd() / "plakta.md"` if it exists, appended after the env files
4. bundled `plakta.example.md`, only when neither env paths nor a project file
   were found

The project file is discovered in the launch working directory only. Do not
search parent directories, Git roots, subdirectories, or alternate filenames.
Deduplicate by `Path.expanduser().resolve()` while preserving first occurrence,
so an env path that points at the same file as `./plakta.md` loads once. Missing
project files are skipped; unreadable project files and all missing/unreadable
env files are fatal. `SERVER_HELP_FILES` is no longer accepted.

`parse_markdown_documents()` parses each file independently and wraps its tree
in one top-level category. The wrapper title is the first `#` heading, or the
file stem when there is no `#`. This prevents same-named headings in different
files from merging and keeps every command bound to its original source node.
Files keep their internal `##`/`###` hierarchy and order. `parse_markdown()`
remains the single-document parser used by tests and by the multi-file wrapper.

## Runtime configuration

Styles and keybindings come from `~/.config/plakta/config.toml` or
`$XDG_CONFIG_HOME/plakta/config.toml`. A missing file means the built-in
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
  distinct (`Tui._hint_spans()`). Single-letter shortcuts are displayed
  uppercase while their actual input token stays lowercase.
- The top shortcut bar is responsive. `_header_hint_spans(width)` hides items
  from `HEADER_HINT_PRIORITY` (lowest priority first), preserving the original
  display order and double-space separators. Use `text_cells()` for width, not
  `len()`. The optional `…` marker must never cause a higher-priority item to be
  hidden. Collapsing is display-only; key handling is unchanged. Do not add
  fixed width breakpoints or change the bottom status bar layout for this.
- Footer position labels (`Outline 1/2`, `Command 1/2`) use the normal text
  style, not the muted/dim style. Pass them through `normal_fields` in
  `_hint_spans()`.
- The bottom-right of the status row carries a dim `plakta` product signature.
  Footer, notice, and search text must be clipped to `_footer_text_width()` so
  they never overwrite it. Do not make the signature accent-colored or bold.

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
| `bash:cmd` fence | one insertable multi-line command block |

An inline command entry uses the HTML comment marker:

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
```

The marker applies only to the **last non-empty inline code before it on the
same line**. Earlier inline code stays ordinary text, code after the marker is
never the command, and a marker with no preceding code is ignored with a
format warning (`_marked_command_inline()`). Never fall back to the first inline
code or mark every code span.

A multi-line command uses a separate fenced block tagged `bash:cmd`:

````markdown
```bash:cmd
docker exec -it nginx /bin/bash
```
````

The whole block is one `entry` node with `command_block=True`; its `command`
preserves internal newlines and indentation minus one trailing fence newline.
No per-line selection. Ordinary fences are display-only and are never commands;
`<!-- cmd -->` does not mark fences. Keep the marker in `build_content_lines()`
when parsing for display (filtered by `inline_spans()` as raw HTML) so the
renderer can map it to the same code span as the parser; only search text uses
`clean_markdown()` to strip it.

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
  `plakta.example.md` by default or assumes the first configured file.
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
  parsed; `PLAKTA_DEBUG_INPUT=<path>` logs raw keys/mouse/escape sequences.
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

Map list-item and command-fence tokens to entries by absolute source line
(`node.start + token.map[0]`), not by order, so nested or skipped items cannot
shift command selection. Keep the `<!-- cmd -->` marker out of display text
while still parsing it for span mapping; search text uses `clean_markdown()`.
The selected command's full wrapped block is highlighted. Every rendered line of
a `bash:cmd` fence carries the same `command_id`, so it occupies one selection
position.

Inline code is rendered without backticks or a custom background. Non-command
inline code and ordinary fenced code blocks use `style.preview.inline_code_fg`
(default `#AAAAAA`). The marked inline code span (the last code before the
marker) is styled `command_inline`: accent foreground plus the configured
`command_bold` weight, so it remains visibly both code and command. A
`bash:cmd` block uses the command style for its whole body. The command prefix
`$` uses the same `command_attr`/`selected_command_attr` as the command text, so
`command_bold` controls both together. Every other inline code span stays
`inline`. Do not add or recolor whitespace around inline code; the renderer must
not invent padding or change `Node.command`, Markdown source, or existing
spaces. On a selected row, use `selected_fg` for ordinary inline code and code
blocks, and keep the actual command accent plus configured bold. Preserve the
code/command distinction when changing `inline_spans()` or command-item
rendering.

The bundled examples exercise headings, lists, inline code, `bash:cmd`
blocks, ordinary fenced output, and the command markers without adding a
separate rendering-test category.

A category with no output commands is not an error: the right pane still shows
its content and PageUp/PageDown scroll it. Enter shows a notice.

## Cache and state

- State: `~/.cache/plakta/sessions/state-<shell-pid>.json`.
- `load_state()` restores expansion/cursor/command/scroll only when the saved
  `md_hash` matches the current document set. A different file or changed
  content starts from `default_expanded()` so the document wrapper opens to its
  `##` categories instead of inheriting stale expansion state.
- Pass `$BASHPID` from the Bash widget; direct `plakta` falls back to `os.getppid()`.
- `STATE_VERSION` is 4 and persists `expanded`, `cursor`, `pane`, `command`,
  `scroll`, and `left_offset`. Older versions are ignored so upgrades start
  with document wrappers expanded.
- `default_expanded()` expands only file/document wrapper nodes (nodes created
  by `parse_markdown_documents`). Do not auto-expand content categories or
  sections; the outline should open at the second heading level.
- The saved cursor is always a heading. `command` is validated against the
  right pane's command list on load; a stale command falls back to the first
  visible command or None.
- Tree cache: `~/.cache/plakta/parsed/tree-v6-<sha1>.pickle`, keyed by the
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
local pid=$BASHPID prefix suffix
cmd=$(plakta --shell-pid "$pid")
prefix=${READLINE_LINE:0:READLINE_POINT}
suffix=${READLINE_LINE:READLINE_POINT}
READLINE_LINE="$prefix$cmd$suffix"
READLINE_POINT=$(( ${#prefix} + ${#cmd} ))
```

Register with `bind -x`; only modify the buffer when `$cmd` is non-empty.
Insertion is at the cursor and preserves text on both sides, including internal
newlines from a `bash:cmd` block. Never append a newline or execute the command.
Verified end-to-end on Bash 5. macOS system Bash 3.2 does not honor the
assignment, but that is not the target environment. Directly running
`plakta` prints the selected command when Enter is pressed.

The installed Bash integration (`$XDG_CONFIG_HOME/plakta/bash.sh`) calls the
`plakta` executable directly. The Zsh integration uses `$$` as the shell PID,
appends the command to `LBUFFER` at the cursor, and leaves `RBUFFER` intact.
Shell integration scripts are generated only when the corresponding source file
exists; `install.sh` must not add a source block for an unavailable integration.
`bind`/`bindkey` registration happens only in interactive shells.

## Commands

```bash
uv run --script plakta.py                  # browse; Enter on a command prints it
uv run --script plakta.py --reset          # clear this session's state
uv run --script plakta.py --md other.md    # alternate single content file
PLAKTA_FILES=a.md:b.md uv run --script plakta.py
uv run --with markdown-it-py python -m unittest discover -s tests -v
```

`PLAKTA_FILES` selects one or more content files; `./plakta.md` is appended
automatically when present. `--md` remains a single-file override. The shebang `#!/usr/bin/env -S uv run --script` allows `./plakta.py` when it is
executable and uv is in PATH. `pyproject.toml` provides the `plakta` entry point
for `uv tool install`. Tests are stdlib `unittest` and cover parser tree shape,
marker extraction, multi-file loading and title fallback, two-pane content
rendering, command/scroll independence, scoped directory/page search,
search-state restoration, state recovery, cache behavior, TUI actions, mouse
logic, marker/command-block parsing, multi-line shell-buffer insertion, and
selected-command stdout purity.

## Install and uninstall scripts

`install.sh` and `uninstall.sh` are POSIX `sh`, never use `sudo`, and only touch
current-user paths. They honor `$XDG_CONFIG_HOME` and `$XDG_CACHE_HOME`, install
the Shell integration into `$XDG_CONFIG_HOME/plakta/`, and update only the Shell
startup file for the detected/selected shell. Marked blocks must be replaced,
not duplicated, and startup files must be backed up before rewriting. The
installer refuses to install without `uv`; it must not silently install `uv`.
PATH checks must normalize entries before comparing: accept `~/.local/bin`,
`$HOME/.local/bin`, `${HOME}/.local/bin`, and absolute forms, and ignore trailing
slashes. Do not compare the raw `PATH` string.
`update.sh` is a thin wrapper that reruns the same idempotent installer, cloning
the repository first when it is executed remotely. `uninstall.sh` removes the
tool and integration but keeps config/cache unless `--purge` (or an explicit
interactive confirmation) is used. Its `.plakta-backup.*` files are snapshots
only: it must edit the current startup file in place and never restore an old
backup over later user edits. Markdown documents are never deleted. Remote
installation clones the Git repository into a temporary directory rather than
depending on other files beside the script.

## Initial content policy

`plakta.example.md` is the English default and `plakta.example-zh-CN.md` is its
Simplified Chinese mirror. They contain exactly eight task categories: disk
space, file sync, HTTP requests, system I/O and network traffic, disk devices,
ports and processes, background tasks and persistent sessions, and SSH keys.
Keep both mirrors structurally aligned, use only the documented `<!-- cmd -->`
and `bash:cmd` command syntax, label simulated output clearly, preserve the
Linux/macOS distinctions, and keep risky operations (rsync, mount/umount)
explained without adding partition/format/repair instructions. README language
links must point to the matching English and Chinese files.

## Manual verification

- `uv run --script plakta.py` opens with each document wrapper expanded to its
  `##` categories (deeper sections collapsed) and the right pane showing the
  selected heading's Markdown immediately. With no `PLAKTA_FILES` and no
  `./plakta.md`, the document wrapper is the example document's `#` title.
- Run from a directory containing `plakta.md`: it loads alone when the env var
  is empty, and loads last after `PLAKTA_FILES` entries when the env var is set.
  Pointing `PLAKTA_FILES` at the same file must not duplicate it; a parent
  directory's `plakta.md` must not be discovered.
- `PLAKTA_FILES=a.md:b.md uv run --script plakta.py` shows two independent
  top-level categories, in the same order as the environment variable. A file
  without `#` uses its stem; a missing file prints an error and exits nonzero.
- Copy `config.example.toml` to `~/.config/plakta/config.toml`, change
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
