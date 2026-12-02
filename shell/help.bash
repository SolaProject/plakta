# Source this file from ~/.bashrc, or try it without installing:
#   source /path/to/helpme/shell/help.bash
#
# SERVER_HELP_HOME can override the install directory.  When unset, it is
# derived from this file's location, so a git checkout works in place.
# SERVER_HELP_UV can override the uv executable/command.

if [[ -z "${SERVER_HELP_HOME:-}" ]]; then
    _helpme_script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
    SERVER_HELP_HOME=$(cd -- "$_helpme_script_dir/.." && pwd)
    unset _helpme_script_dir
fi

: "${SERVER_HELP_UV:=uv}"

helpme() {
    "$SERVER_HELP_UV" run --script "$SERVER_HELP_HOME/help.py" "$@"
}

# Insert the selected command into Readline's buffer.  It is never executed by
# the widget; the user must review it and press Enter themselves.  helpme now
# prints the selected command on stdout, so the widget simply captures it.
_helpme_widget() {
    local cmd pid
    # Capture BASHPID before the command substitution: inside $(...) it would
    # be the PID of the temporary subshell, not this interactive shell.
    pid=$BASHPID
    cmd=$(helpme --shell-pid "$pid")
    if [[ -n "$cmd" ]]; then
        READLINE_LINE="$cmd"
        READLINE_POINT=${#READLINE_LINE}
    fi
}

# bind only makes sense in an interactive shell.
if [[ $- == *i* ]]; then
    bind -x '"\C-g": _helpme_widget'
fi
