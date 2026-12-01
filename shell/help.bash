# Source this file from ~/.bashrc:
#   source /opt/server-help/shell/help.bash

: "${SERVER_HELP_HOME:=/opt/server-help}"

help() {
    "$SERVER_HELP_HOME/.venv/bin/python" "$SERVER_HELP_HOME/help.py" "$@"
}

# Insert the selected command into Readline's buffer.  It is never executed by
# the widget; the user must review it and press Enter themselves.
_help_widget() {
    local cmd pid
    # Capture BASHPID before the command substitution: inside $(...) it would
    # be the PID of the temporary subshell, not this interactive shell.
    pid=$BASHPID
    cmd=$("$SERVER_HELP_HOME/.venv/bin/python" \
        "$SERVER_HELP_HOME/help.py" --pick --shell-pid "$pid")
    if [[ -n "$cmd" ]]; then
        READLINE_LINE="$cmd"
        READLINE_POINT=${#READLINE_LINE}
    fi
}

bind -x '"\C-g": _help_widget'
