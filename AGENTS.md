# AGENTS.md

`helpme` is a lightweight, SSH-friendly interactive help browser for a Linux
server. It uses a single Markdown file, an in-memory curses TUI for navigation,
and Rich for reading. `help --pick` is called from a Bash Readline widget and
must only insert the chosen command into the shell input buffer.

## Target environment

- Runtime: Ubuntu 24.04 (Python 3.12, Bash 5), used over SSH/tmux.
- The dev machine is macOS; do not depend on Homebrew paths or macOS-only behavior.
- Program itself must not require root.
- Runtime deps: `rich`, `markdown-it-py` only. No fzf, questionary, Textual, database, web server, or background daemon.
- Production install: `/opt/server-help/.venv` with `requirements.txt`.

## Layout

```text
help.py                 # thin entrypoint
help.md                 # ONLY content source
requirements.txt
server_help/
  cli.py                # argparse, read once, cache, --pick stdout
  tui.py                # curses navigation/search/key handling
  parser.py             # markdown-it-py AST -> content tree
  navigation.py         # visible nodes, focus, expand/collapse
  search.py             # case-insensitive fuzzy search over own_content
  renderer.py           # Rich reading view outside curses
  state.py              # per-shell-session state
shell/help.bash         # help function + Ctrl+G Readline widget
tests/                  # stdlib unittest suite
```

## Non-negotiable behaviors

- `help.md` is read exactly once per process; never re-read it on key presses.
- Parsing stays in memory. The optional pickle cache is only a startup speedup.
- `--pick` writes **only** the selected command to stdout. All UI/diagnostics go to stderr; never execute the command.
- A normal `help` process cannot modify the parent shell's Readline buffer. Command insertion only works through Ctrl+G / `--pick`.
- Cancellation must leave the existing Readline buffer untouched.
- Inline code is not automatically executable; only marked entries produce commands.
- No fzf or per-key subprocess helper. Navigation is in-process and immediate.

## Markdown conventions and command marking

| Syntax | Meaning |
|---|---|
| `##` | top-level category |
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
invisible in Rich output and stripped before rendering/searching.

## Navigation model

Navigation is a focused drill-down, not a permanently expanded tree:

- Initial view: only top-level categories, all collapsed.
- Enter on a container: focus it and show only its direct children, collapsed.
- Enter on a command entry: pick it in `--pick`; in browse mode show its full content in Rich.
- Right: expand inline in the current focused view; cursor stays.
- Left: collapse; if it cannot collapse, return to the parent focus.
- Backspace in navigation: always return to the parent focus. In search mode it deletes a query character.
- Ctrl+R: root, fully collapsed.
- Ctrl+S: case-insensitive fuzzy search over all nodes; Enter locates the node.
- Ctrl+O: read current node in Rich.

`navigation.visible_nodes(root, expanded, focus)` restricts the list to
`focus.children`. Clear `expanded` when entering a new focus. Use
`reveal_under(node, focus, expanded)`, not `reveal()`, when restoring a cursor:
expanding the focus itself pollutes state.

## curses TUI details

- `tui.py` owns the whole navigation loop. Do not add a fzf process or an
  external per-key helper.
- Use `curses.raw()` and handle Ctrl+C as key `\x03`; this also makes Ctrl+S
  work instead of being terminal XOFF.
- **Critical:** in `--pick` mode stdout is a command-substitution pipe. Curses
  must draw on `/dev/tty`. `Tui._redirect_tty()` dups `/dev/tty` over fds 0/1
  until the TUI exits, then restores the originals before the command is
  printed. Do not remove this.
- Reading a body: save state, `curses.endwin()`, call the Rich `on_read`
  callback, restore with `curses.reset_prog_mode()`, then redraw. Rich output
  must go to the normal terminal so native mouse copy works.
- `renderer.wait_for_enter()` must read one raw byte and restore termios;
  flush pending escape bytes so they do not leak into the TUI.
- Search is pure Python fuzzy matching; no external fuzzy finder.
- Selected-row styling: fill the full row with xterm palette 236 (exact `#303030`), draw a `▍` gutter in palette 172 (nearest 256-color to `#d79921`), and keep all content text default foreground. Do not reintroduce per-type colors (category/command/group). Terminals without 256 colors fall back to reverse video.
- Icons: `▶` expandable/collapsed, `▼` expandable/expanded, `￭` non-command item, `$` insertable command. Bold group labels and empty containers use `￭`.

## Rendering gotchas

`renderer.clean_markdown` must not use `\s` around the marker regex: it eats
the newline after each list item and merges the list. Use `[ \t]*` only.

In `--pick`, containers with no child entries (for example a config-only group)
are not insertable and must show a notice instead of opening a reading page;
Ctrl+O is the explicit way to read them.

## Cache and state

- State: `~/.cache/server-help/state-<shell-pid>.json`.
- Pass `$BASHPID` from the Bash widget; direct `help` falls back to `os.getppid()`.
- `STATE_VERSION` is 2 and persists `focus`, `expanded`, and `cursor`. Version
  1 files are ignored so upgrades start fully collapsed.
- `default_expanded()` is empty; do not reintroduce auto-expanded categories.
- Tree cache: `~/.cache/server-help/tree-v1-<sha1>.pickle`, keyed by the
  `help.md` hash. It stores the whole `Node` tree with pickle (local
  user-owned cache only). Corrupt/stale caches fall back to `parse_markdown`.
- Bump `TREE_CACHE_VERSION` whenever the `Node` shape changes.
- State writes are atomic and failures are ignored so a read-only home does not
  break the tool.
- `help --reset` deletes only the current session's state.

## Bash widget trap

`$BASHPID` inside `cmd=$(... "$BASHPID")` expands to the command-substitution
subshell, not the interactive shell. Capture it first:

```bash
local pid=$BASHPID
cmd=$(/opt/server-help/.venv/bin/python /opt/server-help/help.py --pick --shell-pid "$pid")
READLINE_LINE="$cmd"
READLINE_POINT=${#READLINE_LINE}
```

Register with `bind -x`; only modify `READLINE_LINE` when `$cmd` is non-empty.
Verified end-to-end on Bash 5. macOS system Bash 3.2 does not honor the
assignment, but that is not the target environment. Directly running
`help --pick` only prints the command.

`SERVER_HELP_HOME` is optional: if unset, `shell/help.bash` derives the repo
root from `BASH_SOURCE`, so `source /path/to/helpme/shell/help.bash` works
without installing to `/opt`. `bind` is registered only for interactive shells.

## Commands

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python help.py                 # browse
.venv/bin/python help.py --pick          # widget mode
.venv/bin/python help.py --reset         # clear this session's state
.venv/bin/python help.py --md other.md   # alternate content file
.venv/bin/python -m unittest discover -s tests -v
```

`SERVER_HELP_MD` also overrides the content path. Tests are stdlib `unittest`
and cover parser tree shape, marker extraction, focused navigation, fuzzy
search, state recovery, cache behavior, TUI actions, and `--pick` stdout purity.

## Initial content policy

`help.md` covers Docker, Nginx (Linux + macOS), terminal, tmux, screen, and Git.
Preserve the corrections: `tmux kill-session` (not `kill-name`), a `/bin/sh`
fallback for bash-less containers, and an explicit destructive warning for
`docker system prune`.

## Manual verification

- `help` opens; only top-level categories show initially; Enter drills in,
  Right expands inline, Left backs out.
- The TUI redraws immediately on each key (in-process, no external process).
- Search is case-insensitive and Enter locates the original node.
- Reading exits to Rich, supports native mouse selection (Shift-drag in tmux),
  and any key returns to the TUI.
- Same SSH shell restores position after Esc; different shells stay independent.
- Ctrl+G inserts but never executes; Esc leaves prior input intact.
