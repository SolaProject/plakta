# Copyright (C) 2026 SolaProject
# SPDX-License-Identifier: GPL-3.0-or-later
# Plakta Bash integration. install.sh copies this file to:
#   $XDG_CONFIG_HOME/plakta/bash.sh
#
# Source it from ~/.bashrc. The Ctrl+G widget captures Plakta's stdout and
# inserts the selected command into the Readline buffer; it never executes it.

_plakta_widget() {
    local cmd pid prefix suffix
    # Capture BASHPID before the command substitution: inside $(...) it would
    # be the PID of the temporary subshell, not this interactive shell.
    pid=$BASHPID
    cmd=$(command plakta --shell-pid "$pid")
    if [[ -n "$cmd" ]]; then
        # Insert at the cursor, preserving existing text on both sides.  The
        # command may contain newlines; they are inserted literally and are
        # never submitted automatically.
        prefix=${READLINE_LINE:0:READLINE_POINT}
        suffix=${READLINE_LINE:READLINE_POINT}
        READLINE_LINE="$prefix$cmd$suffix"
        READLINE_POINT=$(( ${#prefix} + ${#cmd} ))
    fi
}

# bind only makes sense in an interactive shell.
if [[ $- == *i* ]]; then
    bind -x '"\C-g": _plakta_widget'
fi
