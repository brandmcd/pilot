#!/bin/bash
# Run from this box: copy the code and bench files to a private folder on the laptop and run one command there.
# Example: bench/voice.sh 'ears_bench.py'    Nothing plays on real speakers and the real microphone is not used.
cd "$(dirname "$0")/.." || exit
tar c *.py bench/*.py $(ls -d bench/old 2>/dev/null) bench/clips test/*.wav | flock /tmp/pilot-lab.lock ~/.local/bin/lenovo "d=/tmp/pilot-voice; rm -rf \$d; mkdir -p \$d && tar x -C \$d && cd \$d && ln -s ~/.local/share/pilot/models models && PYTHONPATH=\$d timeout ${T:-90} ~/.local/share/pilot/venv/bin/python -u bench/$1"
