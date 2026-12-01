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

- Python owns the tree and relaunches fzf after each action. Do not introduce a fzf `reload` state machine for v1.
- Lines are `id<TAB>display`; fzf uses `--with-nth=2` so the ID is hidden and the display field is searchable.
- Do **not** add `--nth=2`: after `--with-nth`, `--nth` indexes the transformed line and breaks matching.
- Navigation keys are collected with `--expect=left,right,ctrl-o,ctrl-s,ctrl-r,esc`.
- `esc` is an expected key so fzf returns the highlighted item; without it, abort loses the cursor position needed for state restore.
- Keys: Enter on category/section/group = expand and move to the first child; Enter on command entry = pick in `--pick`, otherwise show a Ctrl+G hint; Right = expand only; Left = collapse else parent; Ctrl+O = read; Ctrl+S = search; Ctrl+R = root; Esc = quit.
- Cursor positioning needs `--sync` and fzf's `pos(N)` is **1-based**: pass `visible_index + 1` via `start:pos(...)`. Without `--sync`, positioning is unreliable and Enter/Right appear identical.
- Use `--height=95%`: at 100% fzf takes the alternate screen, so every relaunch flashes back to the original terminal. Inline height redraws in place.
- Groups are always expanded; only categories and sections have collapse state.
- Restore the terminal on Esc/Ctrl+C and fzf failure. Treat fzf exit 1/130 as cancel.
- Ctrl+S is terminal XOFF outside raw mode; fzf owns it while the UI is open, and the app does not bind it elsewhere.
- Body text must not be the fzf preview/reading surface.

## Rendering gotcha

`renderer.clean_markdown` must not use `\s` around the marker regex: it eats
the newline after each list item and merges the entire list into one paragraph.
Use `[ \t]*` only.

## State

- Files: `~/.cache/server-help/state-<shell-pid>.json`.
- Pass `$BASHPID` from the Bash widget; direct `help` falls back to `os.getppid()`.
- Persist expanded IDs and cursor ID; validate against the current tree and fall back to the first category.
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
and cover parser tree shape, marker extraction, navigation, own_content search,
state recovery, fzf output parsing, and `--pick` stdout purity.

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
