# helpme

[English](README.md) | [简体中文](README-zh-CN.md)

A lightweight, interactive help browser for Linux servers. It is a single-file Python program with PEP 723 inline dependencies, run through `uv run --script`.

- Only `help.py`, the bundled `help.example.md`, and the optional `shell/help.bash` are required.
- No venv, `requirements.txt`, fzf, or background process is needed.
- Configured Markdown documents are read at startup, then navigation stays entirely in memory.
- `SERVER_HELP_FILES` can point at one or more of your own Markdown files; each file becomes an independent top-level category.
- `helpme`: curses two-pane browsing. The left pane is a heading tree; the right pane shows the selected category's Markdown content live.
- Pressing Enter on a command prints it to stdout. The Ctrl+G widget captures it and inserts it into the Readline input line, and **never executes it automatically**.
- `helpme --reset`: clears the browse position for the current shell session.

## Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
# Or install uv with your distribution/package manager
```

## Install the Help Tool (Ubuntu 24.04)

```bash
sudo mkdir -p /opt/server-help
sudo chown "$USER":"$USER" /opt/server-help
# Put help.py, help.example.md, and shell/ into /opt/server-help

chmod +x /opt/server-help/help.py
```

Add this to `~/.bashrc`:

```bash
source /opt/server-help/shell/help.bash
```

Log in again or run `source ~/.bashrc`. The command is named `helpme`, so it does not override Bash's built-in `help`; both can be used together.

On first run, `uv` installs `markdown-it-py` into the uv cache according to the PEP 723 metadata at the top of `help.py`. You do not need to create a virtual environment manually.

### Try It from the Repository Without Installing

```bash
cd /path/to/helpme
source shell/help.bash
helpme
# Or run directly: uv run --script help.py
```

The script derives `SERVER_HELP_HOME` from its own location. If `uv` is not on `PATH`, set:

```bash
export SERVER_HELP_UV=/path/to/uv
```

## Usage

```bash
helpme                 # Browse; Enter on a command prints it to stdout
helpme --reset         # Reset the browse position for the current shell
```

### Configure Markdown Documents

By default, the program reads `help.example.md` from its own directory. When `SERVER_HELP_FILES` is set, only the files named by the environment variable are loaded, and the example document is not added:

```bash
# Single file
export SERVER_HELP_FILES="$HOME/docs/server.md"

# Multiple files, separated by the Unix path separator ":"
export SERVER_HELP_FILES="$HOME/docs/server.md:$HOME/docs/mac.md"

# Relative paths resolve from the current working directory
export SERVER_HELP_FILES="docs/server.md:docs/mac.md"
```

Each file becomes an independent top-level category on the left; content is never merged. The category name prefers the file's first level-1 heading (`# Title`); if there is no level-1 heading, the filename without the `.md` extension is used. The internal `##`, `###`, and deeper levels keep their original order.

When `SERVER_HELP_FILES` is empty or unset, `help.example.md` is used. If a configured file is missing, unreadable, or fails to parse, the program prints an explicit error and exits instead of silently falling back to the example. `--md` still overrides the environment variable for a single file.

A Chinese version of the sample document is included as `help.example-zh-CN.md`.

## Appearance and Keybinding Configuration

Runtime styles and keybindings are read from:

```text
~/.config/server-help/config.toml
```

When `XDG_CONFIG_HOME` is set, `$XDG_CONFIG_HOME/server-help/config.toml` is used instead. A missing file means the built-in defaults. `config.example.toml` in the repository is a complete example; copy it to the path above and edit as needed:

```bash
mkdir -p ~/.config/server-help
cp config.example.toml ~/.config/server-help/config.toml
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

Mouse: the wheel over the left pane scrolls the outline; clicking anywhere in the left pane focuses it, and clicking a heading also selects it. Clicking the disclosure triangle or double-clicking a heading toggles it. The wheel over the right pane scrolls content; clicking anywhere in the right pane focuses it, and clicking a command also selects it. Double-clicking a command behaves like selecting it and pressing Enter (output, or insertion through Ctrl+G). In the right pane, ↑/↓ move only between commands marked with `<!-- cmd -->`; notes, group labels, and code blocks are never selected. PageUp/PageDown, Home/End, and the wheel only change the scroll position, never the selected command. Both X10 and SGR extended mouse protocols are supported; unrecognized terminal escape sequences are ignored instead of being mistaken for Esc and quitting.

The focused pane uses an accent border and a `●` title marker; the unfocused pane uses a dim border and `○`. Selected categories and commands fill the row with the `#303030` background and a `▍` accent gutter; body text uses the terminal's default foreground. Color terminals use approximate 256-color values, and terminals without 256-color support fall back to reverse video.

Left icons: `▶` expandable but collapsed, `▼` expanded, `￭` a heading with no children. In the right pane, command lines start with `$`, normal entries with `•`, and fenced code blocks use `│` as a left gutter.

`Ctrl+S` turns the bottom status line into a search box. The scope is fixed when search starts, based on which pane has focus:

- **Left outline focused**: searches all document headings. Results replace the left pane and include their category path; on narrow terminals the tail of the path is kept so the title remains visible. Matching is case-insensitive fuzzy matching.
- **Right content focused**: searches the full Markdown content of the current category (commands, notes, normal text, inline code, and code blocks). Results replace the right pane with a location hint and a matching snippet. Matching is case-insensitive substring matching.

Results update as you type; `↑/↓` select a result, `Enter` jumps to it, and `Esc` cancels and restores the pre-search category, expansion state, pane focus, command selection, and scroll position. Locating a command in the right-pane search only selects it; it is never inserted directly. Exit search and press Enter when you want to output it. `Backspace` deletes a character and `Ctrl+U` clears the query.

When mouse capture is enabled, some terminals intercept native drag selection. Hold Shift while dragging (when the terminal supports it), or press `Ctrl+T` to disable mouse capture and use the terminal's native selection/copy. If the mouse still misbehaves in a particular terminal, run `HELPME_DEBUG_INPUT=/tmp/helpme-input.log helpme` to log raw key and mouse input for troubleshooting terminal protocol differences.

`helpme` is a separate child process and **cannot directly modify the parent shell's Readline input buffer**. When running `helpme` directly, pressing Enter on a command in the right pane only prints the command to the terminal. To insert it into the input line, use the `Ctrl+G` Bash widget. The widget captures `helpme`'s stdout and writes it into the Readline buffer; the command is never executed automatically.

## Command Markers

Only entries marked with `<!-- cmd -->` are recognized as insertable commands:

```markdown
- List running containers: `docker ps` <!-- cmd -->
- Config directory: `/etc/nginx`
```

The command is the **last** inline code span in the entry. This prevents paths, keybindings, parameters, and other inline code in the description from being misidentified. The marker is invisible in the right content, search results, and status messages.

The right pane does not show backticks. Non-command inline code uses the dim gray specified by `style.preview.inline_code_fg` (default `#AAAAAA`) with no extra background; code block text uses the same color. The last inline code span in a command entry (the actual output command) uses the accent color, and `style.preview.command_bold` controls whether the `$` prefix and the command text are both bold (enabled by default). Other inline code stays gray. The renderer never adds or changes whitespace around inline code, and the command's original content is preserved. On a selected row, ordinary inline code and code block text use `selected_fg`, while the actual command keeps the accent color and configured bold weight.

## Maintaining Content

The bundled example is `help.example.md` (a Chinese version is available as `help.example-zh-CN.md`). Use it as a reference for your own documents and load them through `SERVER_HELP_FILES`; no extra menu file is needed:

- `#`: the file's top-level category name (prefers the first level-1 heading)
- `##`: a top-level category
- `###`: a section
- `**Bold**`: an optional group heading inside a section
- `-`: a help entry
- Fenced code block: configuration or multi-line examples
- The right pane also supports GitHub Markdown strikethrough, links, image placeholders, ordered lists, nested lists, task lists, and tables; on narrow terminals tables switch to a field-style layout so cells are not truncated

The English sample document ends with a **Markdown Rendering Test** section that exercises these elements so you can check how they look at different terminal widths. Delete it whenever you like.

Markdown is read and parsed once at startup; switching views during the same run does not re-read files. Only after an external edit via `e` is the content re-read and reparsed. The parsed tree is also cached at:

```text
~/.cache/server-help/tree-v5-<sha1 of document paths and contents>.pickle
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
helpme
```

## Browse State

State is stored in `~/.cache/server-help/state-<shell-pid>.json`, isolated per shell session, and records the left-pane expansion/selection, the current pane, the selected right-pane command, and the scroll position. Different SSH windows do not interfere with each other; when Markdown changes invalidate nodes or commands, the state falls back automatically.

## Development and Testing

```bash
# Use uv to provide the test dependency temporarily
uv run --with markdown-it-py \
  python -m unittest discover -s tests -v
```

Tests cover the Markdown parse tree, command marker extraction, multi-file loading, external editor invocation and reload, style/keybinding config loading, two-pane content rendering, command selection and scroll independence, directory/page search, search state restoration, caching, TUI actions, and command output.

## Layout

```text
help.py                  # single-file program (PEP 723 inline dependency)
help.example.md          # built-in English example (default content)
help.example-zh-CN.md    # Chinese example
README.md                # English README (this file)
README-zh-CN.md          # Chinese README
config.example.toml      # style and keybinding configuration example
shell/help.bash          # helpme function and Ctrl+G widget
tests/                   # unittest
```
