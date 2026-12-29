"""Run only inside a private Xvfb display with dbus-run-session and PYTHONPATH=."""
import os
import subprocess
import threading
import time
from pathlib import Path
from unittest.mock import Mock, patch

if os.environ.get("PILOT_TEST_XVFB") != os.environ["DISPLAY"]:
    raise SystemExit("Requires private Xvfb")
from remote import daemon as d
import bar


def click(x, y):
    subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"], check=True)


desk = object.__new__(d.Desktop)
desk.closed = False
desk.pipe = None
desk.held = []
d.HALT = Path.cwd() / "test-stop"
w = d.stop_button(desk)
desk.pause(.1)
assert d.keysym("Return")
x, y = w.get_position()
with patch.object(d, "call", return_value=(False,)), patch.object(desk, "rd") as inject:
    threading.Timer(.1, click, (x + 25, y + 20)).start()
    try:
        desk.run([["wait", "2"], ["key", "a"]])
        raise AssertionError("Stop did not interrupt wait")
    except d.Stop:
        assert d.HALT.exists()
        inject.assert_not_called()
    with patch.object(d, "reply") as reply, patch.object(d, "Desktop") as start:
        d.serve()
        start.assert_not_called()
        reply.assert_called_once_with({"error": d.STOP_MESSAGE})
w.destroy()
app = Mock(busy=True, halted=False, settings={})
ui = bar.Bar(app)
ui.refresh()


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        d.ctx.iteration(False)
        time.sleep(.002)


pump(.25)
worker = threading.Thread(target=ui.passable, args=(True,))
worker.start()
pump(.15)
assert not worker.is_alive()
x, y = ui.window.get_position()
bx, by = ui.stop.translate_coordinates(ui.window, 0, 0)
click(x + bx + 12, y + by + 12)
pump(.15)
app.halt.assert_called_once()
print("Both Stop buttons passed")
