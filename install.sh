#!/bin/bash
# Install or update Pilot on this laptop. Run from the folder holding the app files. Safe to rerun.
set -e
D=~/.local/share/pilot
mkdir -p $D/models ~/.local/share/applications ~/.local/share/icons/hicolor/scalable/apps ~/.local/bin
cp pilot.py bar.py tools.py daemon.py $D/
cp pilot.svg ~/.local/share/icons/hicolor/scalable/apps/pilot.svg
[ -x $D/venv/bin/python ] || ~/.local/bin/uv venv -q --python /usr/bin/python3 --system-site-packages $D/venv
$D/venv/bin/python -c 'import sherpa_onnx' 2>/dev/null || ~/.local/bin/uv pip install -q --python $D/venv/bin/python sherpa-onnx==2.0.4
cd $D/models
V=sherpa-onnx-supertonic-tts-int8-2026-03-06
[ -d $V ] || curl -fsSL https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/$V.tar.bz2 | tar xj
B=https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models
[ -f silero_vad.onnx ] || curl -fsSLO $B/silero_vad.onnx
[ -d sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8 ] || curl -fsSL $B/sherpa-onnx-nemo-parakeet_tdt_ctc_110m-en-36000-int8.tar.bz2 | tar xj
cat > ~/.local/bin/pilot <<'S'
#!/bin/bash
# With no words, start in the background and log timings to pilot.log; otherwise pass the command on.
P=~/.local/share/pilot
case "${1:-open}" in
  open|toggle) exec setsid -f $P/venv/bin/python -u $P/pilot.py "$@" >> $P/pilot.log 2>&1 < /dev/null ;;
  *) exec $P/venv/bin/python $P/pilot.py "$@" ;;
esac
S
chmod +x ~/.local/bin/pilot
F=~/.local/share/applications/pilot.desktop
cat > $F <<S
[Desktop Entry]
Type=Application
Name=Pilot
Comment=Talk to the laptop and it does what you ask
Exec=$HOME/.local/bin/pilot
Icon=$HOME/.local/share/icons/hicolor/scalable/apps/pilot.svg
Terminal=false
Categories=Utility;
StartupNotify=false
S
cp $F ~/Desktop/pilot.desktop
chmod +x ~/Desktop/pilot.desktop
gio set ~/Desktop/pilot.desktop metadata::trusted true
S=org.gnome.settings-daemon.plugins.media-keys
K=/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/pilot/
L=$(gsettings get $S custom-keybindings)
case "$L" in
  *"$K"*) ;;
  "@as []") gsettings set $S custom-keybindings "['$K']" ;;
  *) gsettings set $S custom-keybindings "${L%]}, '$K']" ;;
esac
gsettings set $S.custom-keybinding:$K name Pilot
gsettings set $S.custom-keybinding:$K command "$HOME/.local/bin/pilot toggle"
gsettings set $S.custom-keybinding:$K binding '<Control><Alt>space'
