#!/usr/bin/env bash
# Give the Fluent folder in an Obsidian vault back to the user who runs this
# script, so Obsidian Sync can set file timestamps (fixes "EPERM ... utime").
#
# Usage: scripts/fix-obsidian-ownership.sh <vault>/Fluent
#   Run it as the user Obsidian runs as. It calls sudo itself; running it
#   under sudo also works (ownership then goes to $SUDO_USER).
set -euo pipefail

if [ $# -ne 1 ]; then
  echo "Usage: $0 <path to Fluent/ folder inside the Obsidian vault>" >&2
  exit 2
fi

dir=$(realpath -e -- "$1") || { echo "No such folder: $1" >&2; exit 1; }
[ -d "$dir" ] || { echo "Not a folder: $dir" >&2; exit 1; }

# Guard against chown -R on the wrong place: must sit directly in a vault
# (parent has .obsidian/) and look like a Fluent folder (has data/ or results/).
if [ ! -d "$(dirname "$dir")/.obsidian" ]; then
  echo "Refusing: $(dirname "$dir") is not an Obsidian vault (no .obsidian/)." >&2
  exit 1
fi
if [ ! -d "$dir/data" ] && [ ! -d "$dir/results" ]; then
  echo "Refusing: $dir has no data/ or results/ folder." >&2
  exit 1
fi

user="${SUDO_USER:-$(id -un)}"
if [ "$user" = root ]; then
  echo "Refusing: would give the files to root. Run as the Obsidian user." >&2
  exit 1
fi

sudo_cmd=sudo
[ "$(id -u)" -eq 0 ] && sudo_cmd=

# Owner only; the group (shared with Claude) and permissions stay as they are.
$sudo_cmd chown -R -- "$user" "$dir"
echo "Owner of $dir and everything in it is now $user."

