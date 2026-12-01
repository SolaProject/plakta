# AGENTS.md

`helpme` is a lightweight, SSH-friendly interactive help browser for a Linux
server. `help` opens a tree navigator over `help.md`; `help --pick` is called
from a Bash Readline widget and must only insert the chosen command into the
shell input buffer.

## Target environment

- Runtime: Ubuntu 24.04 (Python 3.12, Bash 5, `fzf` from apt), used over SSH.
- The dev machine is macOS; do not depend on Homebrew paths or macOS-only behavior.
- Program itself must not require root.
- Runtime deps: `rich`, `markdown-it-py`, system `fzf`. No questionary, Textual/curses, database, web server, or daemon.
- Production install: `/opt/server-help/.venv` with `requirements.txt`.

## Layout

```text
help.py                 # thin entrypoint
help.md                 # ONLY content source and knowledge base
requirements.txt
server_help/
  cli.py                # argparse, fzf loop, --pick stdout handling
  parser.py             # markdown-it-py AST -> content tree
  navigation.py         # visible nodes, expand/collapse, cursor helpers
  search.py             # full-tree search over own_content
  renderer.py           # Rich reading view outside fzf
  state.py              # per-shell-session state in ~/.cache/server-help
shell/help.bash         # help function + Ctrl+G Readline widget
tests/                  # stdlib unittest suite
```

Keep parsing, navigation, rendering, and state responsibilities separate.

## Non-negotiable behaviors

- `help.md` is the only content source. Never add YAML/JSON menu or command config files.
- Parse with `markdown-it-py`'s AST, not regex over the whole document. Rich renders; it does not define navigation.
- Long bodies are printed by Rich into the normal terminal, outside fzf, so native mouse selection/copy works.
- `--pick` writes **only** the selected command to stdout. All UI/diagnostics go to stderr; never execute the command or append it as if submitted.
- Cancellation must leave the existing Readline buffer untouched.
- A normal `help` process cannot modify the parent shell's Readline buffer. Command insertion is only supported through Ctrl+G / `--pick`; do not pretend otherwise.
- Inline code is not automatically executable; only marked entries produce commands.

## Markdown conventions and command marking

| Syntax | Meaning |
|---|---|
| `##` | top-level category |
| `###` | section |
| `**bold**` | optional group inside a section |
| `-` list item | help entry |
| inline code | command/param/path/keybinding (ambiguous) |
| fenced block | config, multi-line command, example |

Content tree: category -> section -> optional group -> entry. Sections and
categories may contain entries directly; the group level is optional.

Navigation is a focused drill-down, not a permanently expanded tree:
the initial view shows only top-level categories, all collapsed. Enter focuses
a container and shows only its direct children; Right expands a container
inline inside the current focused view. A node's focused view is identified by
its ID in state.

A command entry must end with the HTML comment marker:

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
```

The command is the **last** `code_inline` span in that list item. This keeps
paths, keybindings, and parameters non-executable. The marker is invisible in
Rich output and must be stripped before rendering/searching.

## Parser details

- `Node.content` is the source slice for the whole subtree; `Node.own_content` excludes descendant ranges.
- Search uses `own_content`; using `content` makes every leaf query match all its ancestors.
- Node IDs are SHA-1 of kind + heading/item path, so they survive normal sessions but change if the title changes. Stale IDs fall back to the root.
- `_assign_ranges` must recurse **before** computing `own_content`, because grandchildren ranges are only known then.

## fzf interaction

- `main()` detects `fzf --version` and selects a mode:
  - fzf >= 0.45: single-process mode using `transform()` + `reload-sync` + `pos`.
  - older fzf or `--legacy`: relaunch fzf after each action (compatibility loop).
- Single-process mode starts a **session-scoped persistent helper**: `help.py --serve` on `127.0.0.1:<random port>` with a random token. It holds the parsed tree in memory and exits when its parent process dies.
- Each fzf binding is `key:transform(<bash /dev/tcp client>)`. `--with-shell=/bin/bash -c` is required for `/dev/tcp`. Do not go back to spawning Python per key.
- The Bash client sends `action<TAB>current-id<TAB>token` and reads one action line. The helper uses the saved cursor when `{1}` is empty (zero-match query); Enter with an empty current ID must be a no-op.
- `transform()` was added in fzf 0.45.0; `reload-sync` and 1-based `pos` exist in 0.44. Ubuntu 24.04 apt fzf is 0.44.1, so it uses the compatibility loop unless the user installs newer fzf.
- Reading/search still leave fzf intentionally, then relaunch navigation; only navigation actions are in-place.
- Keep `cli.py` helper imports lean: Rich is imported lazily in `main()`/`_render`. The persistent helper must not import Rich/Pygments; per-request handling is kept in-memory and normally under 1ms.
- Lines are `id<TAB>display`; fzf uses `--with-nth=2` so the ID is hidden and the display field is searchable.
- Do **not** add `--nth=2`: after `--with-nth`, `--nth` indexes the transformed line and breaks matching.
- Search is forced case-insensitive with `--ignore-case` in both modes.
- Compatibility loop only:
  - `--expect` covers `ctrl-o,ctrl-s,ctrl-r,esc`; `esc` is expected so fzf returns the highlighted item and state can be saved.
  - Left/right are bound to `print(__LEFT__)+accept` / `print(__RIGHT__)+accept`. Do not rely on `--expect=left,right` while a query is active; fzf may keep the key for query cursor movement or accept an empty result.
  - fzf exits with code 1 when left/right is accepted while the query has zero matches. Parse the sentinel payload before treating return code 1 as cancel; otherwise pressing left during a no-match search quits the app.
  - Enter with a zero-match query has no selection and must be a no-op, not a quit. Only a truly empty fzf output (abort) exits.
- Keys: Enter on category/section/group = focus that node and show only its direct children (cursor moves to the first child); Enter on command entry = pick in `--pick`, otherwise show a Ctrl+G hint; Right = expand inline only; Left = collapse else return to the parent focus; Ctrl+O = read; Ctrl+S = search; Ctrl+R = root; Esc = quit.
- `navigation.visible_nodes(root, expanded, focus)` restricts the list to `focus.children`. Enter changes focus, not the expanded set; clear `expanded` when entering so a new focused view starts collapsed.
- Cursor positioning needs `--sync` and fzf's `pos(N)` is **1-based**: pass `visible_index + 1` via `start:pos(...)`. Without `--sync`, positioning is unreliable and Enter/Right appear identical.
- Use `--height=95%`: at 100% fzf takes the alternate screen, so every exit/relaunch flashes back to the original terminal. Inline height avoids the alternate-screen switch. Single-process mode avoids the redraw entirely for navigation; the compatibility loop still redraws once per action.
- Groups are always expanded; only categories and sections have collapse state.
- The header always shows the current focus breadcrumb (`位置: ...`) so a drilled-in view is understandable.
- Restore the terminal on Esc/Ctrl+C and fzf failure. Treat fzf exit 1/130 as cancel.
- Ctrl+S is terminal XOFF outside raw mode; fzf owns it while the UI is open, and the app does not bind it elsewhere.
- Body text must not be the fzf preview/reading surface.

## Rendering gotchas

`renderer.clean_markdown` must not use `\s` around the marker regex: it eats
the newline after each list item and merges the entire list into one paragraph.
Use `[ \t]*` only.

`renderer.wait_for_enter` must read a single raw byte and restore termios,
because Enter-only `input()` makes arrow/Esc look unresponsive and lets only
Ctrl+C escape. Flush pending escape bytes so they do not leak into the next fzf
process.

In `--pick`, containers with no child entries (for example a config-only group)
are not insertable and must show a notice instead of opening a reading page;
Ctrl+O is the explicit way to read them.

## State

- Files: `~/.cache/server-help/state-<shell-pid>.json`.
- Single-process helper files: `~/.cache/server-help/nav-<shell-pid>.list` and `nav-<shell-pid>.result.json`. The result file is one-shot and cleared before each fzf start.
- Parsed tree cache: `~/.cache/server-help/tree-v1-<sha1>.pickle`, keyed by the `help.md` hash. It stores the whole `Node` tree with pickle (local user-owned cache only). Corrupt/stale caches must fall back to `parse_markdown`.
- The helper uses `--md-hash` to load the cache without re-reading/re-parsing Markdown; keep the cache version constant in sync with `Node` shape changes.
- Pass `$BASHPID` from the Bash widget; direct `help` falls back to `os.getppid()`.
- `STATE_VERSION` is 2 and persists `focus`, `expanded`, and `cursor`. Version 1 files are ignored so an upgrade starts fully collapsed.
- `default_expanded()` is empty; do not reintroduce auto-expanded categories.
- Validate the cursor against the focused view; if it is outside that subtree, fall back to the first direct child.
- Use `reveal_under(node, focus, expanded)`, not `reveal()`: expanding the focus node pollutes state and makes the parent view unexpectedly open when backing out.
- State writes are atomic and failures are ignored so a read-only home does not break the tool.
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

This is verified end-to-end on Bash 5: after Ctrl+G and selecting a command,
the command replaces the current Readline line and is not executed. macOS's
system Bash 3.2 does not honor the assignment, but that is not the target
environment. Directly running `help --pick` only prints the command.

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
.venv/bin/python help.py --legacy        # force the relaunch compatibility loop
.venv/bin/python help.py --md other.md   # alternate content file
.venv/bin/python -m unittest discover -s tests -v
```

`SERVER_HELP_MD` also overrides the content path. Tests are stdlib `unittest`
and cover parser tree shape, marker extraction, navigation, own_content search,
focus drill-down, version selection, transform helper actions, state recovery,
fzf output parsing, and `--pick` stdout purity.

## Initial content policy

`help.md` currently covers Docker, Nginx (Linux + macOS), terminal, tmux,
screen, and Git. Preserve the corrections: `tmux kill-session` (not
`kill-name`), a `/bin/sh` fallback for bash-less containers, and an explicit
destructive warning for `docker system prune`.

## Manual verification

- `help` opens; `##`/`###` build categories/sections; Enter/Left/Right behave as above.
- A section body renders with separate list items, correct code blocks, and can be mouse-selected (Shift-drag under tmux).
- Same SSH shell restores position after Esc; different shells stay independent.
- Ctrl+G inserts but never executes; Esc leaves prior input intact; terminal is normal after exit.
