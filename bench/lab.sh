#!/bin/bash
# Copy this tree to my own folder on the laptop and run a command there, in the invisible test desktop.
# The committed daemon.py and desk.py go to base/ for comparison. Needs test/go.sh to have run once.
cd "$(dirname "$0")/.."
L=~/.local/bin/lenovo
B=${BASE:-2474106}
tmp=$(mktemp -d); mkdir $tmp/base $tmp/new
for f in daemon.py desk.py common.py; do git show $B:$f > $tmp/base/$f; cp $f $tmp/new/$f; done
cp bench/*.py $tmp/
(
  flock 9
  tar c -C $tmp . | $L 'mkdir -p /tmp/pilot-t/screen && tar x -C /tmp/pilot-t/screen'
  timeout ${T:-90} $L ". /tmp/pilot-t/env; export DISPLAY=:2 XAUTHORITY=\$(ls -t /tmp/pilot-t/run/.mutter-Xwaylandauth.* | head -1); cd /tmp/pilot-t/screen; $1"
) 9>/tmp/pilot-lab.lock
rm -rf $tmp
