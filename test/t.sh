# usage: t.sh start|shot NAME|say N|cmd ...
. /tmp/pilot-t/env
export PILOT_SETTINGS=/tmp/pilot-t/pilot.json DISPLAY=:2 XAUTHORITY=$(ls -t /tmp/pilot-t/run/.mutter-Xwaylandauth.* | head -1) PATH=$HOME/.local/bin:$PATH
export PILOT_FORCE=${FORCE-1} PILOT_MIC=pilot_mic PILOT_SPEAKER=${SPK-pilot_test} PILOT_SOCK=/tmp/pilot-t/run/pilot.sock PYTHONUNBUFFERED=1
P=${APP-/tmp/pilot-t/app}; V=$HOME/.local/share/pilot/venv/bin/python; cd /tmp/pilot-t
case $1 in
 start) pw-cli ls Node | grep -q pilot_mic || setsid pw-loopback --capture-props='media.class=Audio/Sink node.name=pilot_test priority.session=1' --playback-props='media.class=Audio/Source node.name=pilot_mic priority.session=1' >/dev/null 2>&1 </dev/null &
   sleep 1; pw-cli ls Node | grep -q pilot_mic || { echo no virtual mic; exit 1; }
   $V $P/pilot.py quit 2>/dev/null; sleep 1
   setsid $V $P/pilot.py > app.log 2>&1 < /dev/null & ;;
 say) timeout 15 pw-play -P node.dont-fallback=true --target pilot_test $2.wav ;;
 cmd) shift; timeout 5 $V $P/pilot.py "$@" ;;
 wait) for i in $(seq ${2:-30}); do sleep 1; s=$($V $P/pilot.py status); case "$s" in *'"busy": false'*) break;; esac; done; echo "$s";;
 run) shift; setsid "$@" >/dev/null 2>&1 < /dev/null & ;;
 shot) timeout 15 python3 - $2 "${3:-[]}" <<'P'
import subprocess,json,io,sys,os
from PIL import Image
p=subprocess.Popen(["/usr/bin/python3","/tmp/pilot-t/app/daemon.py"],stdin=-1,stdout=-1)
r=lambda:(lambda h:(h,p.stdout.read(h["size"])))(json.loads(p.stdout.readline()))
r();p.stdin.write(b'{"actions":%s,"force":true}\n' % sys.argv[2].encode());p.stdin.flush();h,b=r()
im=Image.new("RGB",h["screen"])
for x,y,s in h["parts"]: im.paste(Image.open(io.BytesIO(b[:s])),(x,y)); b=b[s:]
im.save(f"/tmp/pilot-t/{sys.argv[1]}.jpg",quality=80); p.stdin.close()
P
 ;;
esac

