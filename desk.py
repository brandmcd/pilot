"""The screen, mouse and keyboard."""
import json
import os
import subprocess
import threading

from common import HOME


class SessionClosed(RuntimeError):
    pass


class Desk:
    """The screen, mouse and keyboard, through daemon.py."""

    def __init__(self, width=None):
        """width asks for screenshots scaled down to that many pixels across. None keeps full size."""
        self.width = width or int(os.environ.get("PILOT_WIDTH") or 0)
        self.scale = 1  # screen pixels per screenshot pixel
        self.p = None
        self.lock = threading.Lock()

    def start(self):
        self.p = subprocess.Popen(["/usr/bin/python3", str(HOME / "daemon.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        first, _ = self.receive(self.p)
        if "error" in first:
            raise RuntimeError(first["error"])

    def receive(self, p):
        if not p:
            raise EOFError
        line = p.stdout.readline()
        if not line:
            raise EOFError
        header = json.loads(line)
        body = p.stdout.read(header["size"])
        if len(body) != header["size"]:
            raise EOFError
        return header, body

    def ask(self, actions, check=None, wait="settle", patience=0):
        """Run the actions and return (why it stopped early or None, JPEG bytes).

        wait is "settle" for a still screen, "open" for a new window, or "none" for no screenshot.
        patience is how many seconds a window may take to open.
        """
        with self.lock:
            for attempt in (1, 2):
                try:
                    if check:
                        check()  # do not start again after a stop
                    if self.p is None or self.p.poll() is not None:
                        self.start()
                    p = self.p
                    if check:
                        check()
                    if not p:
                        raise EOFError
                    p.stdin.write(json.dumps({"actions": actions, "force": bool(
                        os.environ.get("PILOT_FORCE")),
                        "width": self.width, "wait": wait, "patience": patience}).encode() + b"\n")
                    p.stdin.flush()
                    header, body = self.receive(p)
                    break
                except (EOFError, OSError, ValueError):
                    self.stop()
                    # A look is safe to repeat. Actions are not: some may already have happened.
                    if actions or attempt == 2:
                        raise SessionClosed("Screen session closed. Check what happened before trying again.")
            if "error" in header:
                raise RuntimeError(header["error"])
            self.scale = header["scale"]
            return header["problem"], body

    def to_screen(self, x, y):
        """A point in the screenshot as a point on the screen. Actions already take screenshot points."""
        return x * self.scale, y * self.scale

    def stop(self):
        """End the session. The daemon releases held keys when its input closes."""
        p, self.p = self.p, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
            except OSError:
                pass
            threading.Timer(1, p.kill).start()
