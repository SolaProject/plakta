#!/bin/sh
# Copyright (C) 2026 SolaProject
# SPDX-License-Identifier: GPL-3.0-or-later
# Plakta uninstaller.
#
#   ./uninstall.sh            # remove the tool and shell integration
#   ./uninstall.sh --purge    # also remove Plakta's config and cache
#
# Only current-user files are touched. Markdown documents are never deleted.

set -eu

PROJECT=plakta
PURGE=0

usage() {
    cat <<'EOF'
Usage: uninstall.sh [--purge]

  --purge   Also remove Plakta's configuration and cache directories.
            Without this flag, those directories are kept.

The Plakta command, its shell integration scripts, and the marked blocks in
~/.bashrc and ~/.zshrc are removed. Your Markdown documents are never touched.
EOF
}

for arg in "$@"; do
    case $arg in
        --purge) PURGE=1 ;;
        -h|--help) usage; exit 0 ;;
        *)
            printf 'error: unknown option: %s\n' "$arg" >&2
            usage >&2
            exit 2
            ;;
    esac
done

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }

config_base=${XDG_CONFIG_HOME:-"$HOME/.config"}
cache_base=${XDG_CACHE_HOME:-"$HOME/.cache"}
CONFIG_DIR="$config_base/plakta"
CACHE_DIR="$cache_base/plakta"
BIN_DIR="${UV_TOOL_BIN_DIR:-"$HOME/.local/bin"}"

# -------------------------------------------------------------- Python tool

if command -v uv >/dev/null 2>&1; then
    if uv tool uninstall "$PROJECT" >/dev/null 2>&1; then
        say "Removed the Plakta Python tool."
    else
        say "The Plakta Python tool was not installed (or was already removed)."
    fi
else
    warn "uv was not found; skipping 'uv tool uninstall plakta'."
    if [ -e "$BIN_DIR/plakta" ]; then
        warn "$BIN_DIR/plakta still exists. Remove it with uv after installing uv."
    fi
fi

# ------------------------------------------------------ shell integration

removed_integration=0
for name in bash.sh zsh.sh; do
    path="$CONFIG_DIR/$name"
    if [ -e "$path" ]; then
        rm -f "$path" && removed_integration=1 || warn "Could not remove $path."
    fi
done
if [ "$removed_integration" -eq 1 ]; then
    say "Removed Plakta shell integration scripts."
else
    say "No Plakta shell integration scripts were present."
fi

remove_shell_block() {
    rc_file=$1
    [ -f "$rc_file" ] || return 0
    start='# >>> plakta shell integration >>>'
    end='# <<< plakta shell integration <<<'
    if ! grep -Fq "$start" "$rc_file"; then
        return 0
    fi

    # Keep a snapshot of the file before editing. This backup is never
    # restored: the current file is edited in place below, so changes the user
    # made after installation are preserved.
    backup="$rc_file.plakta-backup.$(date +%Y%m%d%H%M%S)"
    suffix=1
    while [ -e "$backup" ]; do
        backup="$backup.$suffix"
        suffix=$((suffix + 1))
    done
    cp -p "$rc_file" "$backup" || {
        warn "Could not back up $rc_file; leaving it unchanged."
        return 0
    }

    tmp="$rc_file.plakta.tmp.$$"
    awk -v start="$start" -v end="$end" '
        $0 == start { skip = 1; next }
        $0 == end   { skip = 0; next }
        !skip       { print }
    ' "$rc_file" > "$tmp" || {
        rm -f "$tmp"
        warn "Could not update $rc_file."
        return 0
    }
    cat "$tmp" > "$rc_file" || {
        rm -f "$tmp"
        warn "Could not write $rc_file."
        return 0
    }
    rm -f "$tmp"
    say "Removed the Plakta block from $rc_file (backup: $backup)."
}

remove_shell_block "$HOME/.bashrc"
remove_shell_block "$HOME/.zshrc"

# ------------------------------------------------------ config and cache

tty_fd=
if [ -t 0 ]; then
    tty_fd=0
elif { exec 3</dev/tty; } 2>/dev/null; then
    tty_fd=3
fi

if [ "$PURGE" -eq 0 ] && [ -n "$tty_fd" ] &&
    { [ -e "$CONFIG_DIR" ] || [ -e "$CACHE_DIR" ]; }; then
    say ""
    say "Configuration and cache were kept:"
    say "  $CONFIG_DIR"
    say "  $CACHE_DIR"
    printf 'Delete both directories now? [y/N]: ' >&2
    answer=
    if [ "$tty_fd" -eq 3 ]; then
        read answer <&3 || answer=
    else
        read answer || answer=
    fi
    case $answer in
        y|Y|yes|YES) PURGE=1 ;;
    esac
fi
if [ "${tty_fd:-}" = "3" ]; then
    exec 3<&-
fi

if [ "$PURGE" -eq 1 ]; then
    for directory in "$CONFIG_DIR" "$CACHE_DIR"; do
        case $directory in
            */plakta) ;;
            *)
                printf 'error: refusing to remove unexpected path: %s\n' "$directory" >&2
                exit 1
                ;;
        esac
        if [ "$directory" = "/" ] || [ -z "$directory" ]; then
            printf 'error: refusing to remove unsafe path: %s\n' "$directory" >&2
            exit 1
        fi
    done
    if [ ! -e "$CONFIG_DIR" ] && [ ! -e "$CACHE_DIR" ]; then
        say "Plakta configuration and cache are already absent."
    else
        say "Deleting configuration and cache:"
        say "  $CONFIG_DIR"
        say "  $CACHE_DIR"
        rm -rf "$CONFIG_DIR" "$CACHE_DIR"
        say "Removed Plakta configuration and cache."
    fi
else
    say "Kept Plakta configuration and cache."
fi

say ""
say "Plakta uninstalled. Your Markdown documents were not touched."
