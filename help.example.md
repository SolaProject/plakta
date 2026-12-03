# Server Help

> `helpme` opens a two-pane browser (outline on the left, content on the right). Press Enter on a command to print it; in a shell, press Ctrl+G to insert it into the input line without executing it.

## Server Maintenance

### Docker

**Runtime**

- Show live resource usage: `docker stats` <!-- cmd -->
- Show a one-time resource snapshot: `docker stats --no-stream` <!-- cmd -->
- List running containers: `docker ps` <!-- cmd -->
- List all containers: `docker ps -a` <!-- cmd -->
- Enter a running container (image includes bash): `docker exec -it <container> /bin/bash` <!-- cmd -->
- Enter a running container (image has no bash): `docker exec -it <container> /bin/sh` <!-- cmd -->
- Follow the last 100 log lines: `docker logs -f --tail 100 <container>` <!-- cmd -->

**Cleanup**

- Remove an image: `docker rmi <image>` <!-- cmd -->
- Remove a container: `docker rm <container>` <!-- cmd -->
- Remove unused containers, networks, and images: `docker system prune` <!-- cmd -->
- **Warning**: `docker system prune` deletes unused containers, networks, and dangling images. Check the impact before running it, and do not run it without understanding the consequences.

### Nginx (Linux)

**Service Management**

- Start the service: `sudo systemctl start nginx` <!-- cmd -->
- Restart the service: `sudo systemctl restart nginx` <!-- cmd -->

**Common Paths**

- Log directory: `/var/log/nginx`
- Config directory: `/etc/nginx`

### Nginx (macOS)

**Service Management**

- Start the service: `brew services start nginx` <!-- cmd -->
- Restart the service: `brew services restart nginx` <!-- cmd -->

**Common Paths**

- Log directory: `/opt/homebrew/var/log/nginx`
- Config directory: `/opt/homebrew/etc/nginx`

## Terminal

- Search command history: Ctrl+r; press Ctrl+r again for the previous match
- Move to the beginning of the line: Ctrl+a
- Move to the end of the line: Ctrl+e
- Reuse the last argument of the previous command: Esc + .

## Terminal Multiplexers

### tmux

**Daily Workflow**

- Create a named session: `tmux new -s <name>` <!-- cmd -->
- Detach (the task keeps running in the background): Ctrl+b then d
- Reattach: `tmux attach -t <name>` <!-- cmd -->
- Kill a session from outside: `tmux kill-session -t <name>` <!-- cmd -->

**Other Shortcuts**

- List sessions: `tmux ls` <!-- cmd -->
- Switch sessions: Ctrl+b then s
- Rename a session: Ctrl+b then $
- Enter copy/scroll mode: Ctrl+b then [; use / to search, q or Esc to exit

**Configuration File**

```conf
# ~/.tmux.conf
set -g mouse on
set -g history-limit 10000
```

### screen

**Daily Workflow**

- Create a named session: `screen -S <name>` <!-- cmd -->
- Detach (the task keeps running in the background): Ctrl+a then d
- Reattach: `screen -r <name/id>` <!-- cmd -->
- Kill a session from outside: `screen -S <name> -X quit` <!-- cmd -->
- Kill a session from inside: `exit` or Ctrl+d <!-- cmd -->

**Other Shortcuts**

- List sessions: `screen -ls` <!-- cmd -->
- Rename a session: Ctrl+a then `:sessionname <name>`
- Enter copy/scroll mode: Ctrl+a then [

## Git

- Stop tracking a single file (keep the local file): `git rm --cached <file>` <!-- cmd -->
- Stop tracking a folder (keep the local files): `git rm -r --cached <folder>` <!-- cmd -->

## Markdown Rendering Test

> This whole section checks how the right pane displays GitHub Markdown elements. Delete it whenever you like.

### Basic Syntax

**Text Styles**

- Bold: **this is bold text**
- Italic: *this is italic text*
- Bold italic: ***this is bold italic text***
- Strikethrough: ~~this text has been deleted~~
- Inline code: `systemctl status nginx`
- Link: [GitHub](https://github.com)
- Autolink: <https://example.com>
- Image: ![example image alt text](https://example.com/image.png)
- Escaped character: \*this is not italic\*

A normal paragraph can combine **bold**, *italic*, ~~strikethrough~~, `inline code`, and a [link](https://example.com), so you can check multiple styles on one line.

> This is a block quote.
>
> It can contain **bold**, `inline code`, and a [link](https://example.com).
>
> > This is a nested quote, used to check that quote levels stay readable.

---

### Lists and Tasks

**Unordered List**

- First item
- Second item
  - Nested item A
  - Nested item B
    - An even deeper item
- Third item

**Ordered List**

1. First step
2. Second step
   1. Sub-step one
   2. Sub-step two
3. Third step

**Task List**

- [x] Completed task
- [ ] Incomplete task
- [ ] Task with inline code: `docker ps`

### Tables

| Command | Description | Example |
|:---|:---:|---:|
| `docker ps` | List containers | `docker ps` |
| `docker logs` | View logs | `docker logs -f <c>` |
| `git status` | Git status | `git status` |

### Code Blocks

```bash
# Multi-line command example
docker ps --format 'table {{.Names}}\t{{.Status}}'
docker logs -f --tail 100 <container>
```

```python
for i in range(3):
    print(i)
```

### Long Text and Wrapping

This is a fairly long paragraph used to check how the right pane wraps text on narrow terminals. The program wraps by terminal cell width while keeping English text and inline code such as `docker exec -it <container> /bin/sh` readable.

- Long entry: This is a long help description used to verify that the right pane keeps the correct indentation and stays readable after wrapping without affecting command selection.
- Command entry: `docker run --rm -it --name demo alpine /bin/sh` <!-- cmd -->
