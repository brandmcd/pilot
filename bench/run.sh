#!/bin/bash
# Run a timing script on the laptop, under the shared lock, in a private folder removed afterwards.
# Example: bench/run.sh codex.py '{"threads": [{"label": "a", "model": "gpt-6.1-terra", "tier": "priority",
#   "turns": [{"text": "Open the menu."}]}]}'
cd "$(dirname "$0")"
L=~/.local/bin/lenovo D=/tmp/pilot-t/bench-model
exec 9>/tmp/pilot-lab.lock && flock 9
tar c -C . shared.py faketools.py codex.py claude.py app.py screen.jpg -C .. brains.py common.py pilot.py tools.py |
  $L "mkdir -p $D && tar x -C $D"
printf '%s' "$2" | timeout ${T:-75} $L "cd $D && PATH=\$HOME/.local/bin:\$PATH python3 $1 \"\$(cat)\""
$L "rm -rf $D"
