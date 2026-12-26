#!/bin/bash
# Run from this box: copy the app and test scripts to a private test copy on the laptop, start the
# invisible desktop if needed, run the given commands there, and bring screenshots back to ./shots.
# Quit the app before the commands end, since the next run may belong to someone else.
# Example: test/go.sh 't start; sleep 5; t say 1; t wait 20; t shot a; cat app.log; t cmd quit'
cd "$(dirname "$0")/.." && mkdir -p test/shots
exec 9>/tmp/pilot-lab.lock && flock 9  # one test at a time: they share the laptop and its test desktop
L=~/.local/bin/lenovo
tar c *.py bench/spoken.py test/*.sh test/*.py test/*.wav | $L 'mkdir -p /tmp/pilot-t/app && tar x -C /tmp/pilot-t/app && cd /tmp/pilot-t && cp app/test/* . && rm -f *.jpg
ln -sfn ~/.local/share/pilot/models app/models
systemctl --user is-active -q pilot-testdesk || { systemd-run --user --collect -q --unit pilot-testdesk bash /tmp/pilot-t/desk.sh; sleep 6; }'
timeout ${T:-70} $L "cd /tmp/pilot-t; t() { bash t.sh \"\$@\"; }; $1"
$L 'cd /tmp/pilot-t; ls *.jpg >/dev/null 2>&1 && tar c *.jpg' | tar x -C test/shots 2>/dev/null
true
