# Copyright (C) 2026 SolaProject
# SPDX-License-Identifier: GPL-3.0-or-later
# Plakta Zsh integration. install.sh copies this file to:
#   $XDG_CONFIG_HOME/plakta/zsh.sh
#
# Source it from ~/.zshrc. The Ctrl+G widget captures Plakta's stdout and
# inserts the selected command into the ZLE buffer; it never executes it.

plakta-insert() {
    local cmd
    cmd=$(command plakta --shell-pid "$$") || return
    if [[ -n "$cmd" ]]; then
        # Insert at the cursor, keeping both LBUFFER and RBUFFER.  Newlines in
        # the command are literal; the widget never submits the buffer.
        LBUFFER="${LBUFFER}${cmd}"
    fi
}

if [[ -o interactive ]]; then
    zle -N plakta-insert 2>/dev/null || true
    bindkey '^G' plakta-insert 2>/dev/null || true
fi
