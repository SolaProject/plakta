# Plakta

[English](README.md) | [简体中文](README-zh-CN.md)

Plakta is a lightweight, interactive help browser for Linux servers and terminals. It is a single-file Python program with PEP 723 inline dependencies, and it can also be installed as a normal per-user `uv tool`.

![Plakta demo](assets/demo.gif)

- The source is one file, `plakta.py`; the bundled `plakta.example.md` is the default content source.
- No system-wide installation, venv, `requirements.txt`, fzf, or background process is needed.
- Configured Markdown documents are read at startup, then navigation stays entirely in memory.
- `PLAKTA_FILES` can point at one or more of your own Markdown files; each file becomes an independent top-level category.
- A `plakta.md` file in the current working directory is discovered automatically and appended after the environment files.
- `plakta`: curses two-pane browsing. The left pane is a heading tree; the right pane shows the selected category's Markdown content live.
- Pressing Enter on a command prints it to stdout. The Ctrl+G widget captures it and inserts it into the shell input line, and **never executes it automatically**.
- `plakta --reset`: clears the browse position for the current shell session.

## Installation

Plakta is installed per user with `uv tool`. No `sudo`, system package manager, or system-wide Python changes are involved.

### Quick install

From a local checkout:

```bash
git clone https://github.com/SolaProject/plakta.git
cd plakta
./install.sh
```

Or run the installer directly:

```bash
curl -fsSL https://raw.githubusercontent.com/SolaProject/plakta/main/install.sh | sh
```

The remote form fetches the repository with `git` into a temporary directory, installs it, and then removes the temporary checkout. It does not depend on any other file being present next to the downloaded script.

The installer:

- checks that `uv` is available and points to the official installation documentation if it is not (it never installs `uv` silently);
- installs or upgrades Plakta with `uv tool install`;
- installs the Bash integration to `$XDG_CONFIG_HOME/plakta/bash.sh` and, when available, the Zsh integration to `$XDG_CONFIG_HOME/plakta/zsh.sh`;
- updates a clearly marked block in `~/.bashrc` or `~/.zshrc`, backing up the file first and never duplicating the block;
- warns you when `~/.local/bin` is not on `PATH` and shows the line to add;
- creates the configuration and cache directories without deleting existing user files.

Only the shell you are actually using is configured. If the installer cannot detect it, it asks you to choose Bash or Zsh, or to skip shell integration.

### Install with uv directly

If you prefer to manage the tool yourself:

```bash
uv tool install /path/to/plakta
```

Then source the integration script from your shell configuration:

```bash
# Bash
source "${XDG_CONFIG_HOME:-$HOME/.config}/plakta/bash.sh"

# Zsh
source "${XDG_CONFIG_HOME:-$HOME/.config}/plakta/zsh.sh"
```

`bash.sh` and `zsh.sh` are created by `install.sh`. Running `uv tool install` alone installs only the `plakta` command, not the Ctrl+G shell widget.

### If uv is missing

Install uv using its official installer or your package manager:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Official documentation: <https://docs.astral.sh/uv/getting-started/installation/>

Reopen the shell, then run `install.sh` again.

### PATH

`uv tool` installs executables into `~/.local/bin` by default. If that directory is not on `PATH`, add it once in the startup file for your shell:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Do not add the same line to multiple startup files. The installer reports this situation but does not edit `PATH` for you.

### Try it without installing

```bash
git clone https://github.com/SolaProject/plakta.git
cd plakta
uv run --script plakta.py
# Or select a command, then insert it with the widget after sourcing:
source shell/plakta.bash
```

The script derives its sample document from its own location, so it works directly from a checkout.

### Update

Updating is the same idempotent operation as installing. From a checkout:

```bash
git pull
./update.sh
```

Or run the remote update wrapper:

```bash
curl -fsSL https://raw.githubusercontent.com/SolaProject/plakta/main/update.sh | sh
```

`update.sh` reinstalls the current source with `uv tool install --force` and refreshes the managed shell integration without duplicating configuration blocks. Running `./install.sh` again has the same effect.

### Uninstall

```bash
./uninstall.sh
```

This removes the `plakta` tool, the integration scripts, and the marked shell configuration blocks. Your Markdown documents, configuration, and cache are kept.

The `.plakta-backup.*` files are snapshots only. The uninstaller never restores an old backup; it edits the current `.bashrc` / `.zshrc` in place and removes only the marked Plakta block, so changes you made after installation are preserved.

To remove the configuration and cache as well, run:

```bash
./uninstall.sh --purge
```

The uninstaller is safe to run repeatedly.

## Usage

```bash
plakta                 # Browse; Enter on a command prints it to stdout
plakta --reset         # Reset the browse position for the current shell
```

The top shortcut bar fits the terminal width. When space is short it hides low-priority hints first, using `…` to show that some are folded; hidden shortcuts remain active.

### Configure Markdown Documents

Documents are combined in this order:

1. files named by `PLAKTA_FILES`, in the order given;
2. `./plakta.md` in the launch working directory, appended last if it exists;
3. the bundled `plakta.example.md`, only when neither of the above exists.

```bash
# Global manual, plus the current project's ./plakta.md automatically
export PLAKTA_FILES="$HOME/docs/server.md"

# Multiple files, separated by the Unix path separator ":"
export PLAKTA_FILES="$HOME/docs/server.md:$HOME/docs/mac.md"

# Relative paths resolve from the current working directory
export PLAKTA_FILES="docs/server.md:docs/mac.md"
```

The project file is only `./plakta.md` in the directory where Plakta is launched. Parent directories, subdirectories, Git roots, and other filenames are not searched.

Duplicate paths are ignored after resolving them to absolute paths, so specifying `./plakta.md` through `PLAKTA_FILES` does not load it twice. The first occurrence keeps its position.

Each file becomes an independent top-level category on the left; content is never merged. The category name prefers the file's first level-1 heading (`# Title`); if there is no level-1 heading, the filename without the `.md` extension is used. The internal `##`, `###`, and deeper levels keep their original order.

A missing `./plakta.md` is simply skipped. A missing or unreadable file named by `PLAKTA_FILES`, or an unreadable `./plakta.md`, prints an explicit error and exits without silently falling back to the example. `--md` remains a single-file override and bypasses automatic discovery.

A Chinese version of the sample document is included as `plakta.example-zh-CN.md`.

## Appearance and Keybinding Configuration

Runtime styles and keybindings are read from:

```text
~/.config/plakta/config.toml
```

When `XDG_CONFIG_HOME` is set, `$XDG_CONFIG_HOME/plakta/config.toml` is used instead. A missing file means the built-in defaults. `config.example.toml` in the repository is a complete example; copy it to the path above and edit as needed:

```bash
mkdir -p ~/.config/plakta
cp config.example.toml ~/.config/plakta/config.toml
```

### `language` — user interface language

The top-level `language` option selects the user interface language. The default is English.

```toml
language = "en"     # English (default)
# language = "zh-CN"  # Simplified Chinese
```

The option also accepts `zh`, `zh-Hans`, `en-US`, and similar tags. Unknown values fall back to English. Document content is not translated; only the built-in UI labels, status messages, and command-line help change.

### `[style]` shared styles

| Field | Description | Default |
|---|---|---|
| `accent_color` | Accent color: headings, commands, borders, search highlights | `#d79921` |
| `default_fg` | Normal body foreground | `default` |
| `default_bg` | Normal body background | `default` |
| `selected_fg` | Selected row foreground | `default` |
| `selected_bg` | Selected row background | `#303030` |
| `selection_marker` | Gutter marker for selected rows | `▍` |
| `search_marker` | Prefix for search results | `▸` |
| `focus_marker` | Focused pane title marker | `●` |
| `unfocused_marker` | Unfocused pane title marker | `○` |

### `[style.outline]` outline pane

| Field | Description | Default |
|---|---|---|
| `collapsed` | Collapsed icon | `▶` |
| `expanded` | Expanded icon | `▼` |
| `leaf` | Leaf node icon | `￭` |
| `ratio` | Width ratio, 0.1–0.9 | `0.36` |
| `min_width` | Minimum width, 8–80 | `16` |

### `[style.preview]` preview pane

| Field | Description | Default |
|---|---|---|
| `bullet` | Normal list item marker | `•` |
| `command` | Output command marker | `$` |
| `heading` | Subheading marker | `▎` |
| `code_gutter` | Fenced code block gutter | `│` |
| `quote_gutter` | Block quote gutter | `│` |
| `rule` | Horizontal rule character | `─` |
| `inline_code_fg` | Inline code and code block foreground | `#AAAAAA` |
| `command_bold` | Bold both the `$` marker and insertable commands | `true` |

Colors accept `#RRGGBB`, `#RGB`, a 256-color palette index (`0`–`255`), or `default`. Terminals without 256-color support fall back to the nearest available basic color.

Keybindings live in the `[keys]` table, for example:

```toml
[keys]
edit = "x"
search = "ctrl+f"
up = "k"
down = "j"
quit = "q"
```

Supported names include `esc`, `tab`, `enter`, `backspace`, `space`, arrow keys, `home`, `end`, `pageup`, `pagedown`, `delete`, `insert`, `f1`–`f12`, `ctrl+a`–`ctrl+z`, and single characters. See `config.example.toml` for every field. Invalid values keep the field's default; malformed TOML reports to stderr and continues with the default configuration.

The two panes start at roughly 36% / 64% width and can be adjusted with `style.outline.ratio` and `style.outline.min_width`. The left outline shows only Markdown headings (`##`, `###`); group labels and command entries appear in the right content pane. Each document wrapper starts expanded so its `##` categories are visible; deeper `###` groups stay collapsed. Moving the left selection refreshes the right pane immediately; Enter is not required. Switching to the right pane keeps the current preview position and does not auto-scroll to a command; the first `↑/↓` reveals and focuses an output command.

| Key | Left outline | Right content |
|---|---|---|
| ↑ / ↓ | Move the category selection | Move between output commands |
| ← / → | Collapse / expand a category; → switches to the right pane on a leaf | ← returns to the outline; → does nothing |
| Ctrl+A | Expand all outline headings | Expand all outline headings |
| Ctrl+E | Collapse all outline headings | Collapse all outline headings |
| Tab | Switch to the right pane | Switch to the left pane |
| e | Edit the Markdown file owning the current category | Edit the Markdown file owning the current preview |
| Enter | Focus the right preview pane | Output the current command to stdout |
| Backspace | Return to the parent category | Return to the left outline |
| PageUp / PageDown | Scroll the category list | Scroll the right content |
| Home / End | Jump to the first / last category | Jump to the start / end of the right content |
| Ctrl+S | Search all category titles | Search the full current page |
| Ctrl+R | Reset the outline (expand to level-2 headings) | Reset the outline (expand to level-2 headings) |
| Ctrl+T | Enable / disable mouse capture | Enable / disable mouse capture |
| Esc | Quit (cancel while searching) | Quit (cancel while searching) |

Enter in the outline only switches focus to the right preview pane; it no longer expands or enters a child category. Press `←` or `Backspace` in the right pane to return to the outline. The right arrow follows strict priority: expand a collapsed heading; do nothing if it is already expanded; switch to the right preview pane when there are no child headings to expand. Expanding, collapsing, or resetting the outline never changes the selected command or scroll position in the right pane; if collapsing or resetting hides the current selection, the cursor moves to the nearest visible parent.

Mouse: the wheel over the left pane scrolls the outline; clicking anywhere in the left pane focuses it, and clicking a heading also selects it. Clicking the disclosure triangle or double-clicking a heading toggles it. The wheel over the right pane scrolls content; clicking anywhere in the right pane focuses it, and clicking a command also selects it. Double-clicking a command behaves like selecting it and pressing Enter (output, or insertion through Ctrl+G). In the right pane, ↑/↓ move only between insertable commands: marked inline commands and whole `bash:cmd` blocks; notes, group labels, ordinary code blocks, and plain inline code are never selected. PageUp/PageDown, Home/End, and the wheel only change the scroll position, never the selected command. Both X10 and SGR extended mouse protocols are supported; unrecognized terminal escape sequences are ignored instead of being mistaken for Esc and quitting.

The focused pane uses an accent border and a `●` title marker; the unfocused pane uses a dim border and `○`. Selected categories and commands fill the row with the `#303030` background and a `▍` accent gutter; body text uses the terminal's default foreground. Color terminals use approximate 256-color values, and terminals without 256-color support fall back to reverse video.

Left icons: `▶` expandable but collapsed, `▼` expanded, `￭` a heading with no children. In the right pane, command lines start with `$`, normal entries with `•`, and fenced code blocks use `│` as a left gutter.

`Ctrl+S` turns the bottom status line into a search box. The scope is fixed when search starts, based on which pane has focus:

- **Left outline focused**: searches all document headings. Results replace the left pane and include their category path; on narrow terminals the tail of the path is kept so the title remains visible. Matching is case-insensitive fuzzy matching.
- **Right content focused**: searches the full Markdown content of the current category (commands, notes, normal text, inline code, and code blocks). Results replace the right pane with a location hint and a matching snippet. Matching is case-insensitive substring matching.

Results update as you type; `↑/↓` select a result, `Enter` jumps to it, and `Esc` cancels and restores the pre-search category, expansion state, pane focus, command selection, and scroll position. Locating a command in the right-pane search only selects it; it is never inserted directly. Exit search and press Enter when you want to output it. `Backspace` deletes a character and `Ctrl+U` clears the query.

When mouse capture is enabled, some terminals intercept native drag selection. Hold Shift while dragging (when the terminal supports it), or press `Ctrl+T` to disable mouse capture and use the terminal's native selection/copy. If the mouse still misbehaves in a particular terminal, run `PLAKTA_DEBUG_INPUT=/tmp/plakta-input.log plakta` to log raw key and mouse input for troubleshooting terminal protocol differences.

`plakta` is a separate child process and **cannot directly modify the parent shell's input buffer**. When running `plakta` directly, pressing Enter on a command in the right pane only prints the command to the terminal. To insert it into the input line, use the `Ctrl+G` Bash or Zsh widget. The widget captures `plakta`'s stdout and inserts it at the cursor, preserving text on both sides. Multi-line `bash:cmd` content keeps its internal newlines and indentation; the command is never executed automatically.

## Command Markers

### Inline commands

A `<!-- cmd -->` marker applies only to the **last inline code span before it on
the same line**. That code span is the insertable command; every other inline
code on the line remains ordinary text:

```markdown
- Open a shell: use `docker exec` with image `nginx`. <!-- cmd -->
```

Here only `nginx` is insertable. `docker exec` stays ordinary inline code. A
line without the marker is never a command, and the first inline code on a line
is not treated as a command automatically.

If a marker has no inline code before it, it is ignored with a format warning so
no empty command item is created. Code after the marker does not become the
command.

```markdown
- List running containers: `docker ps` <!-- cmd -->
- Config directory: `/etc/nginx`
```

### Multi-line commands

Use a fenced code block tagged `bash:cmd`. The whole block is one selectable
command and is inserted as one unit:

````markdown
```bash:cmd
docker exec -it nginx /bin/bash
```
````

Internal newlines and indentation are preserved. There is no per-line command
selection. Ordinary fenced blocks such as `bash`, `shell`, or `python` are not
insertable, and `<!-- cmd -->` is not used to mark fenced blocks.

The marker/comment is invisible in the right content, search results, and status
messages.

The right pane does not show backticks. Non-command inline code uses the dim gray specified by `style.preview.inline_code_fg` (default `#AAAAAA`) with no extra background; code block text uses the same color. The marked inline code span, or the whole `bash:cmd` block, uses the accent color, and `style.preview.command_bold` controls whether the `$` prefix and the command text are both bold (enabled by default). Other inline code stays gray. The renderer never adds or changes whitespace around inline code, and the command's original content is preserved. On a selected row, ordinary inline code and code block text use `selected_fg`, while the actual command keeps the accent color and configured bold weight.

## Maintaining Content

The bundled example is `plakta.example.md` (a Chinese version is available as `plakta.example-zh-CN.md`). Use it as a reference for your own documents and load them through `PLAKTA_FILES`; no extra menu file is needed:

- `#`: the file's top-level category name (prefers the first level-1 heading)
- `##`: a top-level category
- `###`: a section
- `**Bold**`: an optional group heading inside a section
- `-`: a help entry
- Fenced code block: configuration or multi-line examples
- The right pane also supports GitHub Markdown strikethrough, links, image placeholders, ordered lists, nested lists, task lists, and tables; on narrow terminals tables switch to a field-style layout so cells are not truncated

The bundled example is organized around practical tasks such as disk usage, rsync, HTTP checks, I/O statistics, disk devices, ports, background sessions, and SSH keys.

Markdown is read and parsed once at startup; switching views during the same run does not re-read files. Only after an external edit via `e` is the content re-read and reparsed. The parsed tree is also cached at:

```text
~/.cache/plakta/parsed/tree-v6-<sha1 of document paths and contents>.pickle
```

The cache is invalidated automatically when the document contents or path order change; a corrupt cache falls back to normal parsing. The cache only affects startup speed, not in-memory navigation.

## Editing Documents

Press `e` in the outline or preview pane. The program finds the Markdown file that owns the selected category or preview content, suspends curses, restores the terminal, and launches an external editor:

- `$EDITOR` is preferred; an unset or empty value falls back to `vim`.
- For Vim-family editors (`vim`, `vi`, `nvim`, etc.), a `+line` argument is added so the editor opens at the current category or selected command. Other editors receive only the file path.
- `$EDITOR` may contain arguments, for example `export EDITOR="vim -u NONE"`.
- After the editor exits, all configured documents are re-read and reparsed, and the outline and preview are refreshed instead of reusing the old tree.
- The previous focus, expansion state, selected node, right-pane scroll position, and selected command are restored where possible. If a renamed heading can no longer be matched by path, the cursor falls back to that file's top-level wrapper.
- If the editor fails to start or exits nonzero, the curses UI resumes with a notice; commands are never executed automatically, and Markdown is never reformatted automatically.

```bash
export EDITOR=vim
plakta
```

## Browse State

State is stored in `~/.cache/plakta/sessions/state-<shell-pid>.json`, isolated per shell session, and records the left-pane expansion/selection, the current pane, the selected right-pane command, and the scroll position. Different SSH windows do not interfere with each other; when Markdown changes invalidate nodes or commands, the state falls back automatically.

## Development and Testing

```bash
# Use uv to provide the test dependency temporarily
uv run --with markdown-it-py \
  python -m unittest discover -s tests -v
```

Tests cover the Markdown parse tree, command marker extraction, multi-file loading, external editor invocation and reload, style/keybinding config loading, two-pane content rendering, command selection and scroll independence, directory/page search, search state restoration, caching, TUI actions, and command output.

## Layout

```text
plakta.py                  # single-file program (PEP 723 inline dependency)
plakta.example.md          # built-in English example (default content)
plakta.example-zh-CN.md    # Chinese example
README.md                  # English README (this file)
README-zh-CN.md            # Chinese README
LICENSE                    # GPL-3.0-or-later license text
config.example.toml        # style and keybinding configuration example
pyproject.toml             # packaging and `plakta` CLI entry point
install.sh                 # per-user installer
update.sh                  # reinstall/update wrapper
uninstall.sh               # per-user uninstaller
shell/plakta.bash          # Bash Ctrl+G widget
shell/plakta.zsh           # Zsh Ctrl+G widget
tests/                     # unittest
```

## License

Licensed under the GNU General Public License, version 3 or (at your option) any later version (GPL-3.0-or-later). See [LICENSE](LICENSE) for the full text.

Copyright (C) 2026 SolaProject.
