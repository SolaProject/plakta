# AGENTS.md

Greenfield repo: no source files yet. Build the tool described by the project requirements. This file records the decisions and traps a future session must not rediscover.

## What this is

`helpme` — a lightweight, SSH-friendly interactive help browser for a Linux server. `help` opens a tree navigator over one Markdown file; `help --pick` is called from a Bash Readline widget and must only insert the chosen command into the shell input buffer.

## Target environment

- Runtime target: Ubuntu 24.04 (Python 3.12, Bash 5, `fzf` installed via apt), used over SSH.
- The dev machine is macOS with Python 3.9. Do not depend on Homebrew paths, macOS-only behavior, or Python 3.12-only syntax without checking.
- Program itself must not require root.
- Allowed runtime deps: `rich`, `markdown-it-py`, system `fzf`. No questionary, no Textual/curses framework, no database, no web server, no daemon.
- Use `requirements.txt`; install into `/opt/server-help/.venv` in production.

## Layout (intended)

```text
help.py                 # thin entrypoint
requirements.txt
help.md                 # ONLY content source; also the initial knowledge base
server_help/
  cli.py                # arg parsing: browse, --pick, --reset
  parser.py             # markdown-it-py AST -> content tree
  navigation.py         # visible nodes, expand/collapse, cursor
  search.py             # fuzzy search over full tree
  renderer.py           # Rich rendering of a section into the real terminal
  state.py              # per-shell-session state persistence
```

Modules may be merged, but keep parsing, navigation, rendering, and state responsibilities separate.

## Non-negotiable behaviors

- `help.md` is the only source of help content. Never add YAML/JSON menu or command config files; categories come from Markdown headings.
- Parse with `markdown-it-py`'s AST. Do not regex the whole document. Rich renders; it must not decide navigation structure.
- Long help bodies are printed by Rich into the normal terminal (outside fzf) so native mouse selection/copy works. Do not make fzf preview the primary reading surface.
- `--pick` must write **only** the selected command to stdout. No logs, warnings, or Rich output on stdout in this mode (send diagnostics to stderr).
- Never execute a selected command and never append a newline as if submitting it. Cancellation/Esc must leave the existing input buffer untouched.
- Inline code is not automatically a command: it may be a path, keybinding, parameter, or placeholder. Do not invent an implicit "all backticks are executable" rule.

## Markdown conventions

| Syntax | Meaning |
|---|---|
| `##` | top-level category |
| `###` | section |
| `**bold**` | group label inside a section |
| `-` list item | help entry |
| inline code | command/param/path/keybinding (ambiguous) |
| fenced block | config, multi-line command, example |

- Content tree: category -> section -> optional group -> entry. Sections such as 终端操作 and Git have entries directly under the section, so the group level must be optional.
- Reading a node renders its Markdown subtree with headings, lists, bold, and fenced code (syntax highlighted).
- Search must cover the full content tree, not only currently expanded nodes, and results must retain their category/section context.
- Node IDs must be stable across sessions and derivable from content (heading path / item text), not list indices. Handle stale IDs after `help.md` edits.

## Initial help.md content

Seed it with the specified Docker, Nginx (Linux + macOS), terminal, tmux, screen, and Git material. Keep these spec corrections rather than the superseded examples: `tmux kill-session` (not `kill-name`); note containers may lack bash (show `/bin/sh`); flag `docker system prune` as destructive; include `docker stats --no-stream`.

## Command marking — unresolved

The marker for "this entry is insertable" is **not confirmed**. Proposed default: trailing HTML comment so Markdown stays readable and the marker renders invisibly:

```markdown
- 查看运行中容器：`docker ps` <!-- cmd -->
```

Confirm with the user before implementing. Requirements: no separate command file; paths/keys/params never misidentified; supports spaces, quotes, pipes, and other shell metacharacters; unmarked content still readable.

## Interaction / fzf

- fzf has no tree widget. Python generates the currently visible node list, calls fzf, reads the result, updates state, and relaunches fzf. This loop is the intended v1; do not over-engineer fzf `reload` or a state machine early.
- Use fzf `--expect` for arrows/Esc/Ctrl keys and capture the key result alongside the selection; otherwise those keys are consumed and unseen by Python.
- Keys: Enter = enter category/section or pick entry; Right = expand only; Left = collapse, else go to parent; Esc = quit; Ctrl+S = search; Ctrl+R = root.
- Restore the terminal on Esc/Ctrl+C and fzf failure; never leave the tty in raw/alternate-screen state.
- Ctrl+S is terminal XOFF (flow control). Account for this (e.g. `stty -ixon` around the interaction or rely deliberately on fzf raw mode); do not let the terminal freeze.
- Body text must not be stuffed into fzf candidates as the reading mechanism.

## State

- Store state under `~/.cache/server-help/`, keyed per shell session (pass `$BASHPID` from the Bash widget).
- Persist current node, expansion set, and category/section context. Restore on next `help` in the same session; sessions must not overwrite each other.
- No daemon. Tolerate missing/corrupt state and nodes removed by content edits (fall back to root).
- Provide `help --reset`.

## Bash widget trap

`$BASHPID` inside `cmd=$(... "$BASHPID")` expands to the command-substitution subshell, not the interactive shell. Capture the PID first, then pass it:

```bash
local pid=$BASHPID
cmd=$(/opt/server-help/.venv/bin/python /opt/server-help/help.py --pick --shell-pid "$pid")
READLINE_LINE="$cmd"
READLINE_POINT=${#READLINE_LINE}
```

Register with `bind -x`; only modify `READLINE_LINE` when `$cmd` is non-empty.

## Dev commands

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python help.py            # browse
.venv/bin/python help.py --pick     # command selection (widget mode)
.venv/bin/python help.py --reset    # clear saved state
```

There is no test harness yet. When adding tests, keep the dependency footprint small and cover parser tree shape, node-ID stability, full-tree search, command extraction (including quotes/pipes), and stale state recovery.

## Manual verification (must hold)

- `help` opens; `##`/`###` become categories/sections; Enter/Left/Right behave as above.
- Full content renders with correct code blocks and can be mouse-selected in a real terminal (Shift-drag under tmux).
- Same SSH shell restores position; different shells stay independent.
- Ctrl+G inserts but never executes; Esc leaves prior input intact; terminal is normal after exit.
