# Plakta Example Manual

> A practical day-to-day manual for Linux and macOS. Replace placeholders such as `<source>`, `<port>`, `/dev/...`, and `user@host` before running anything. Commands marked as insertable can be sent to the shell input line, but Plakta never executes them automatically.

## Disk Space

### Show subdirectory sizes

`du` reports how much disk space each immediate subdirectory uses.

- GNU/Linux: `du -h --max-depth=1 .` <!-- cmd -->
- macOS: `du -h -d 1 .` <!-- cmd -->

The current directory is included as `.`. GNU `du` uses `--max-depth`, while macOS `du` uses `-d`. Human-readable sizes are approximate and can differ from file-manager reports because they round values and count allocated blocks.

### Find files larger than 1 GB

- Both Linux and macOS: `find . -type f -size +1G -print` <!-- cmd -->

This searches the current directory and its subdirectories. `-type f` limits results to regular files, and `-size +1G` means larger than about 1 GB. Avoid GNU-only options such as `-printf` if you need the same command to work on macOS.

## File Sync

### Sync a local directory with rsync

`<source>` and `<destination>` are placeholders for real directory paths. Keep the quotes so the shell does not interpret `<` and `>` as redirection. Replace them only after checking both paths.

- Install a newer rsync on macOS: `brew install rsync` <!-- cmd -->

```bash:cmd
rsync -ah --info=progress2 \
  --exclude='.cache/' \
  --exclude='node_modules/' \
  "<source>/" "<destination>/"
```

Notes:

- The trailing `/` on `<source>/` copies the **contents** of the source directory into the destination. Without it, rsync creates a subdirectory named after the source.
- `--exclude='.cache/'` and `--exclude='node_modules/'` skip those directories.
- `--info=progress2` shows one overall progress line. `-v` is intentionally not used because it prints every file name.
- macOS's built-in rsync is usually old and does not support `--info=progress2`. Install a newer version with Homebrew if the option is rejected.

Example output (simulated; the numbers vary):

```text
      1,234,567,890  42%   12.34MB/s    0:01:23 (xfr#12, to-chk=45/78)
```

This command can overwrite or delete files at the destination. Review the source and destination carefully before running it.

## HTTP Requests

### Check an HTTP response status code

```bash:cmd
curl -sS -o /dev/null \
  -w 'HTTP Status: %{http_code}\n' \
  https://www.google.com/
```

`-sS` hides the progress meter but still shows errors. `-o /dev/null` discards the response body, and `-w` prints the status code. The website must be reachable from your network.

Example output (simulated; the actual status can change):

```text
HTTP Status: 200
```

## System I/O and Network Traffic

### Disk read/write statistics

Linux uses `iostat`, which is normally provided by the `sysstat` package:

- Install on Ubuntu/Debian: `sudo apt install sysstat` <!-- cmd -->
- Show extended disk statistics every second: `iostat -dx 1` <!-- cmd -->

macOS includes `iostat`:

- `iostat -d 1` <!-- cmd -->

The two tools are not equivalent. Their columns, sampling behavior, and accounting differ, so compare trends on the same platform rather than treating the output as interchangeable.

### Network interface traffic

Linux uses `sar`, also from `sysstat`:

- `sar -n DEV 1` <!-- cmd -->

macOS uses the built-in `netstat`:

- `netstat -I en0 -w 1` <!-- cmd -->

`en0` is only an example interface name. Replace it with the interface you actually want to inspect; Wi-Fi, Ethernet, VPN, and virtual interfaces may use different names. The Linux and macOS output formats and counters are not identical.

## Disk Device Management

### List disk devices

- Linux: `lsblk -f` <!-- cmd -->
- macOS: `diskutil list` <!-- cmd -->

### List mount points

- Linux: `findmnt` <!-- cmd -->
- macOS: `mount` <!-- cmd -->

### Mount a disk

- Linux: `sudo mount /dev/sdb1 /mnt/data` <!-- cmd -->
- macOS: `diskutil mount /dev/disk4s1` <!-- cmd -->

`/dev/sdb1`, `/dev/disk4s1`, and `/mnt/data` are examples only. Use the device and mount point that match your system. Mounting and unmounting usually require administrator privileges.

### Unmount a disk

- Linux: `sudo umount /mnt/data` <!-- cmd -->
- macOS: `diskutil unmount /dev/disk4s1` <!-- cmd -->

Make sure no process is still using files on the disk. This manual does not cover partitioning, formatting, or disk repair, because those operations can destroy data.

## Ports and Processes

### Find the process using a port

- `lsof -nP -i :8080` <!-- cmd -->
- If permission is insufficient: `sudo lsof -nP -i :8080` <!-- cmd -->

Replace `8080` with the port you are investigating. `-n` avoids DNS lookups and `-P` avoids service-name lookups, which usually makes the command faster. The same command is available on Linux and macOS; some minimal Linux installations may need the `lsof` package.

## Background Tasks and Persistent Sessions

### Move a foreground Bash job to the background

1. Press `Ctrl+Z` to suspend the current foreground job.
2. Resume it in the background: `bg` <!-- cmd -->
3. Remove it from the current shell's job table: `disown` <!-- cmd -->

`Ctrl+Z` sends a stop signal, `bg` continues the stopped job in the background, and `disown` removes the job from Bash's job control. `disown` does **not** move the process into a new session and does not guarantee that it survives terminal closure or an SSH disconnect. Use this only for appropriate Bash job-control situations.

### Run a long-lived session with tmux

tmux is not installed by default on every Linux or macOS system.

- Ubuntu/Debian: `sudo apt install tmux` <!-- cmd -->
- macOS: `brew install tmux` <!-- cmd -->

Start a named session:

- `tmux new -s mytask` <!-- cmd -->

Detach from the session by pressing `Ctrl+B`, then `D`. The session keeps running in the background and retains an interactive terminal that can be reconnected later.

- Reconnect: `tmux attach -t mytask` <!-- cmd -->
- List sessions: `tmux ls` <!-- cmd -->

Unlike a plain background job, tmux keeps an interactive terminal session that can be detached and reattached.

## SSH Key Management

### Generate an Ed25519 key

- `ssh-keygen -t ed25519` <!-- cmd -->

The command asks where to save the key and whether to set a passphrase. Pressing Enter accepts the default location. Protect the private key; only the matching `.pub` file is copied to servers.

### Copy the public key to a server

- `ssh-copy-id user@host` <!-- cmd -->

Replace `user@host` with the remote username and host address. Some macOS installations do not include `ssh-copy-id`; install it with Homebrew:

- `brew install ssh-copy-id` <!-- cmd -->
