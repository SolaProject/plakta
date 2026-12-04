#!/bin/sh
# Update an installed Plakta.
#
# Updating is the same idempotent operation as installing: install.sh upgrades
# the uv tool and refreshes the managed shell integration without duplicating
# configuration blocks.
#
# Local checkout:
#   ./update.sh
# Remote:
#   curl -fsSL https://raw.githubusercontent.com/USERNAME/plakta/main/update.sh | sh

set -eu

DEFAULT_REPO_URL="https://github.com/USERNAME/plakta.git"
REPO_URL="${PLAKTA_REPO_URL:-$DEFAULT_REPO_URL}"

say() { printf '%s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

script_dir=
if [ -f "$0" ] && [ "$0" != "sh" ] && [ "$0" != "bash" ]; then
    script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd) || script_dir=
fi

if [ -n "$script_dir" ] && [ -f "$script_dir/install.sh" ]; then
    say "Updating Plakta from $script_dir ..."
    status=0
    sh "$script_dir/install.sh" "$@" || status=$?
    exit "$status"
fi

# Running from a downloaded script: fetch the latest repository, then use its
# installer. The temporary checkout is removed on exit.
case $REPO_URL in
    *USERNAME*) die "PLAKTA_REPO_URL still contains the USERNAME placeholder; set it to the real repository URL." ;;
esac
command -v git >/dev/null 2>&1 || die "Remote update needs git. Install git and try again."
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/plakta-update.XXXXXX") ||
    die "Could not create a temporary directory."
cleanup() {
    rm -rf "$TMP_DIR"
}
trap cleanup EXIT HUP INT TERM

say "Fetching the latest Plakta from $REPO_URL ..."
git clone --depth 1 "$REPO_URL" "$TMP_DIR/repo" ||
    die "Could not clone $REPO_URL."

status=0
sh "$TMP_DIR/repo/install.sh" "$@" || status=$?
exit "$status"
