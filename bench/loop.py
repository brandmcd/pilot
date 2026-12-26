"""A private virtual speaker wired into a private virtual microphone, so no test touches real audio."""
import atexit
import os
import subprocess
import time

SINK, MIC = "pv_sink", "pv_mic"


def nodes():
    return subprocess.run(["pw-cli", "ls", "Node"], capture_output=True, text=True).stdout


def start():
    p = subprocess.Popen(["pw-loopback", f"--capture-props=media.class=Audio/Sink node.name={SINK} priority.session=1",
                          f"--playback-props=media.class=Audio/Source node.name={MIC} priority.session=1"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(p.kill)
    os.environ.update(PILOT_SPEAKER=SINK, PILOT_MIC=MIC)
    time.sleep(1)
    # A missing target falls back to the real speakers or microphone, so stop here instead.
    assert f'"{SINK}"' in nodes() and f'"{MIC}"' in nodes(), "no private loopback"
