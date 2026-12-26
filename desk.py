"""The screen, mouse and keyboard."""
import io
import json
import os
import subprocess
import threading

from common import HOME


class SessionClosed(RuntimeError):
    pass


class Desk:
    """The screen, mouse and keyboard, through daemon.py."""

    def __init__(self):
        self.p = None
        self.lock = threading.Lock()

    def start(self):
        from PIL import Image
        self.p = subprocess.Popen(["/usr/bin/python3", str(HOME / "daemon.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.screen = None
        self.image = Image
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

    def ask(self, actions, check=None):
        """Run the actions and return (why it stopped early or None, JPEG bytes)."""
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.p is None or self.p.poll() is not None:
                        self.start()
                    p = self.p
                    if check:
                        check()
                    if not p:
                        raise EOFError
                    p.stdin.write(json.dumps({"actions": actions, "force": bool(
                        os.environ.get("PILOT_FORCE"))}).encode() + b"\n")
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
            if self.screen is None:
                self.screen = self.image.new("RGB", header["screen"])
            for x, y, size in header["parts"]:
                self.screen.paste(self.image.open(io.BytesIO(body[:size])), (x, y))
                body = body[size:]
            out = io.BytesIO()
            self.screen.save(out, "JPEG", quality=80)
            return header["problem"], out.getvalue()

    def stop(self):
        """End the session. The daemon releases held keys when its input closes."""
        p, self.p = self.p, None
        if p and p.poll() is None:
            try:
                p.stdin.close()
            except OSError:
                pass
            threading.Timer(1, p.kill).start()
