#!/bin/sh
# Plakta installer.
#
# Local checkout:
#   ./install.sh
# Remote:
#   curl -fsSL https://raw.githubusercontent.com/USERNAME/plakta/main/install.sh | sh
#
# This installs only for the current user. It never uses sudo and never
# modifies system-wide files.

set -eu

DEFAULT_REPO_URL="https://github.com/USERNAME/plakta.git"
# Before publishing, replace USERNAME in DEFAULT_REPO_URL (or set
# PLAKTA_REPO_URL when running the script) with the real repository owner.
REPO_URL="${PLAKTA_REPO_URL:-$DEFAULT_REPO_URL}"

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

config_base=${XDG_CONFIG_HOME:-"$HOME/.config"}
cache_base=${XDG_CACHE_HOME:-"$HOME/.cache"}
CONFIG_DIR="$config_base/plakta"
CACHE_DIR="$cache_base/plakta"
SESSIONS_DIR="$CACHE_DIR/sessions"
PARSED_DIR="$CACHE_DIR/parsed"
BIN_DIR="${UV_TOOL_BIN_DIR:-"$HOME/.local/bin"}"

SOURCE_DIR=
CLEANUP_DIR=
cleanup() {
    if [ -n "${CLEANUP_DIR:-}" ]; then
        rm -rf "$CLEANUP_DIR"
    fi
}
trap cleanup EXIT HUP INT TERM

# ---------------------------------------------------------------- source tree

if [ -n "${PLAKTA_SOURCE_DIR:-}" ]; then
    SOURCE_DIR=$PLAKTA_SOURCE_DIR
else
    script_dir=
    if [ -f "$0" ] && [ "$0" != "sh" ] && [ "$0" != "bash" ]; then
        script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd) || script_dir=
    fi
    if [ -n "$script_dir" ] &&
        [ -f "$script_dir/pyproject.toml" ] &&
        [ -f "$script_dir/plakta.py" ]; then
        SOURCE_DIR=$script_dir
    fi
fi

if [ -z "$SOURCE_DIR" ]; then
    case $REPO_URL in
        *USERNAME*) die "PLAKTA_REPO_URL still contains the USERNAME placeholder; set it to the real repository URL." ;;
    esac
    command -v git >/dev/null 2>&1 || die "Remote installation needs git. Install git and try again."
    CLEANUP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/plakta-install.XXXXXX") ||
        die "Could not create a temporary directory."
    say "Fetching Plakta from $REPO_URL ..."
    git clone --depth 1 "$REPO_URL" "$CLEANUP_DIR/repo" ||
        die "Could not clone $REPO_URL."
    SOURCE_DIR="$CLEANUP_DIR/repo"
fi

[ -f "$SOURCE_DIR/pyproject.toml" ] || die "pyproject.toml not found in $SOURCE_DIR."
[ -f "$SOURCE_DIR/plakta.py" ] || die "plakta.py not found in $SOURCE_DIR."
[ -f "$SOURCE_DIR/shell/plakta.bash" ] || die "shell/plakta.bash not found in $SOURCE_DIR."

# ---------------------------------------------------------------------- uv

if ! command -v uv >/dev/null 2>&1; then
    cat >&2 <<'EOF'
error: uv is required to install Plakta, but it was not found on PATH.

Install uv using its official installer or your package manager:

  curl -LsSf https://astral.sh/uv/install.sh | sh

Official installation documentation:
  https://docs.astral.sh/uv/getting-started/installation/

After installing uv, reopen the shell and run this installer again.
Plakta does not install uv automatically.
EOF
    exit 1
fi

# -------------------------------------------------------------- Python tool

say "Installing Plakta with uv tool ..."
uv tool install --force "$SOURCE_DIR" || die "uv tool install failed; Plakta was not installed."

PLAKTA_EXE=
if [ -x "$BIN_DIR/plakta" ]; then
    PLAKTA_EXE="$BIN_DIR/plakta"
elif command -v plakta >/dev/null 2>&1; then
    PLAKTA_EXE=$(command -v plakta)
else
    die "uv reported success, but the plakta executable was not found in $BIN_DIR or on PATH."
fi

"$PLAKTA_EXE" --help >/dev/null 2>&1 ||
    die "The plakta executable was found at $PLAKTA_EXE but could not be run."

# ------------------------------------------------------------- directories

mkdir -p "$CONFIG_DIR" "$SESSIONS_DIR" "$PARSED_DIR" ||
    die "Could not create the Plakta configuration or cache directories."

install_managed_file() {
    source_file=$1
    target_file=$2
    if [ -f "$target_file" ] && cmp -s "$source_file" "$target_file"; then
        return 0
    fi
    if [ -f "$target_file" ]; then
        backup="$target_file.plakta-backup.$(date +%Y%m%d%H%M%S)"
        suffix=1
        while [ -e "$backup" ]; do
            backup="$backup.$suffix"
            suffix=$((suffix + 1))
        done
        cp -p "$target_file" "$backup" ||
            die "Could not back up $target_file."
        say "Backed up $target_file to $backup"
    fi
    install -m 0644 "$source_file" "$target_file"
}

install_managed_file "$SOURCE_DIR/shell/plakta.bash" "$CONFIG_DIR/bash.sh" ||
    die "Could not install the Bash integration script."

if [ -f "$SOURCE_DIR/shell/plakta.zsh" ]; then
    install_managed_file "$SOURCE_DIR/shell/plakta.zsh" "$CONFIG_DIR/zsh.sh" ||
        die "Could not install the Zsh integration script."
fi

# ---------------------------------------------------------- shell detection

detect_shell() {
    if [ -n "${PLAKTA_SHELL:-}" ]; then
        printf '%s\n' "$PLAKTA_SHELL"
        return
    fi
    if command -v ps >/dev/null 2>&1; then
        pid=${PPID:-}
        hops=0
        while [ "$hops" -lt 8 ]; do
            case $pid in
                ''|*[!0-9]*) break ;;
            esac
            [ "$pid" -gt 1 ] || break
            comm=$(ps -o comm= -p "$pid" 2>/dev/null | sed 's|.*/||' | tr -d '[:space:]') || comm=
            case $comm in
                bash|zsh)
                    printf '%s\n' "$comm"
                    return
                    ;;
                fish|tcsh|csh|nu|elvish|xonsh)
                    # A known, unsupported interactive shell is more reliable
                    # than $SHELL, so ask instead of editing the wrong file.
                    printf '\n'
                    return
                    ;;
            esac
            pid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d '[:space:]') || break
            hops=$((hops + 1))
        done
    fi
    case ${SHELL:-} in
        */bash) printf 'bash\n' ;;
        */zsh) printf 'zsh\n' ;;
        *) printf '\n' ;;
    esac
}

choose_shell() {
    read_fd=
    if [ -t 0 ]; then
        read_fd=0
    elif { exec 3</dev/tty; } 2>/dev/null; then
        read_fd=3
    else
        printf '\n'
        return
    fi

    printf '\n' >&2
    printf 'Could not reliably detect the current shell.\n' >&2
    printf 'Choose shell integration: [1] Bash  [2] Zsh  [s] Skip: ' >&2
    answer=
    if [ "$read_fd" -eq 3 ]; then
        read answer <&3 || answer=
        exec 3<&-
    else
        read answer || answer=
    fi
    case $answer in
        1|b|B|bash|Bash) printf 'bash\n' ;;
        2|z|Z|zsh|Zsh) printf 'zsh\n' ;;
        *) printf '\n' ;;
    esac
}

shell_name=$(detect_shell)
if [ -z "$shell_name" ]; then
    shell_name=$(choose_shell)
fi

case $shell_name in
    bash)
        RC_FILE="$HOME/.bashrc"
        INTEGRATION_FILE="$CONFIG_DIR/bash.sh"
        ;;
    zsh)
        if [ -f "$CONFIG_DIR/zsh.sh" ]; then
            RC_FILE="$HOME/.zshrc"
            INTEGRATION_FILE="$CONFIG_DIR/zsh.sh"
        else
            warn "Zsh integration is not available in this build; skipping shell setup."
            RC_FILE=
            INTEGRATION_FILE=
        fi
        ;;
    *)
        RC_FILE=
        INTEGRATION_FILE=
        ;;
esac

# -------------------------------------------------------- shell rc blocks

escape_double_quotes() {
    printf '%s' "$1" | sed -e 's/[\\"$`]/\\&/g'
}

update_shell_block() {
    rc_file=$1
    integration_file=$2
    start='# >>> plakta shell integration >>>'
    end='# <<< plakta shell integration <<<'
    tmp="$rc_file.plakta.tmp.$$"

    if [ -f "$rc_file" ]; then
        awk -v start="$start" -v end="$end" '
            $0 == start { skip = 1; next }
            $0 == end   { skip = 0; next }
            !skip       { print }
        ' "$rc_file" > "$tmp" || {
            rm -f "$tmp"
            die "Could not update $rc_file."
        }
    else
        : > "$tmp" || die "Could not create $rc_file."
    fi

    # Make sure the existing content ends with a newline before the block.
    if [ -s "$tmp" ]; then
        endings=$(tail -c 1 "$tmp" | wc -l | tr -d ' ')
        if [ "$endings" -eq 0 ]; then
            printf '\n' >> "$tmp"
        fi
    fi

    escaped=$(escape_double_quotes "$integration_file")
    {
        printf '%s\n' "$start"
        printf '[ -f "%s" ] && . "%s"\n' "$escaped" "$escaped"
        printf '%s\n' "$end"
    } >> "$tmp" || {
        rm -f "$tmp"
        die "Could not write the Plakta shell integration block."
    }

    if [ -f "$rc_file" ] && cmp -s "$tmp" "$rc_file"; then
        rm -f "$tmp"
        say "Shell integration in $rc_file is already up to date."
        return 0
    fi

    if [ -f "$rc_file" ]; then
        backup="$rc_file.plakta-backup.$(date +%Y%m%d%H%M%S)"
        suffix=1
        while [ -e "$backup" ]; do
            backup="$backup.$suffix"
            suffix=$((suffix + 1))
        done
        cp -p "$rc_file" "$backup" || {
            rm -f "$tmp"
            die "Could not back up $rc_file."
        }
        say "Backed up $rc_file to $backup"
    fi

    if [ -f "$rc_file" ]; then
        cat "$tmp" > "$rc_file" || {
            rm -f "$tmp"
            die "Could not write $rc_file."
        }
    else
        mv "$tmp" "$rc_file" || die "Could not create $rc_file."
    fi
    rm -f "$tmp"
}

if [ -n "$RC_FILE" ]; then
    update_shell_block "$RC_FILE" "$INTEGRATION_FILE"
else
    warn "Skipping shell integration. Run with PLAKTA_SHELL=bash or PLAKTA_SHELL=zsh to choose one."
fi

# ------------------------------------------------------------------- PATH

normalize_path_entry() {
    _path_value=$1
    while [ "$_path_value" != "/" ] &&
        [ "${_path_value%/}" != "$_path_value" ]; do
        _path_value=${_path_value%/}
    done
    case $_path_value in
        "~") _path_value=$HOME ;;
        "~/"*) _path_value="$HOME/${_path_value#\~/}" ;;
        '$HOME') _path_value=$HOME ;;
        '$HOME/'*) _path_value="$HOME/${_path_value#\$HOME/}" ;;
        '${HOME}') _path_value=$HOME ;;
        '${HOME}/'*) _path_value="$HOME/${_path_value#\$\{HOME\}/}" ;;
    esac
    printf '%s' "$_path_value"
}

bin_dir_normalized=$(normalize_path_entry "$BIN_DIR")
path_ok=0
old_ifs=$IFS
IFS=:
for path_entry in ${PATH:-}; do
    entry_normalized=$(normalize_path_entry "$path_entry")
    if [ "$entry_normalized" = "$bin_dir_normalized" ]; then
        path_ok=1
        break
    fi
done
IFS=$old_ifs

if [ "$path_ok" -eq 0 ]; then
    warn "$BIN_DIR is not in PATH, so the plakta command will not be found in new shells."
    say ""
    say "Add this line to your shell configuration:"
    printf '  export PATH="%s:$PATH"\n' "$BIN_DIR"
    say "Do not add it to more than one startup file."
fi

# ---------------------------------------------------------------- summary

say ""
say "Plakta installed successfully."
say "Executable: $PLAKTA_EXE"
if [ -n "$RC_FILE" ]; then
    say "Shell integration: $INTEGRATION_FILE"
    say "Reload your shell with: . \"$RC_FILE\""
else
    say "Shell integration was not configured."
fi
say "Use Ctrl+G to insert the selected command without executing it."
if [ "$path_ok" -eq 0 ]; then
    say "Remember to add $BIN_DIR to PATH as shown above."
fi
