"""Pilot's input and screen half: one warm session, driven over stdin and stdout.

desk.py sends one JSON request per line. Each reply is a JSON header line followed by
header["size"] bytes, one JPEG of the screen. The session ends when stdin closes, when it sits
idle, or when GNOME closes it.
"""
import io
import json
import os
import sys
import time

import gi

gi.require_version("Gst", "1.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gio, GLib, GLibUnix, Gst
from PIL import Image

RD = "org.gnome.Mutter.RemoteDesktop"
SC = "org.gnome.Mutter.ScreenCast"
IDLE = "org.gnome.Mutter.IdleMonitor"
BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}
KEYS = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L", "super": "Super_L",
        "enter": "Return", "esc": "Escape", "tab": "Tab", "backspace": "BackSpace",
        "delete": "Delete", "space": "space", "up": "Up", "down": "Down", "left": "Left",
        "right": "Right", "pageup": "Page_Up", "pagedown": "Page_Down", "home": "Home", "end": "End"}
IDLE_EXIT = 120  # seconds without a request before the session closes
QUIET = 0.15  # the screen counts as settled after this long without a change
ENCODE_AFTER = 0.025  # quiet enough to start encoding, past one frame at 60 a second
SETTLE_MIN, SETTLE_NO_CHANGE, SETTLE_MAX = 0.2, 0.35, 1.0
WINDOW_ROWS = 300
OPEN_QUIET, OPEN_NO_CHANGE = 0.25, 2  # the same for a window that is opening
THIN = 8  # pixel columns, enough for a cursor and a scrollbar
CLICK_PAUSE = 0.01  # before, during and after each press; 0.03 before, tested with bench/reliable.py
TAKEOVER = 1.5  # physical input this recent means Brandon is using the laptop
LAG = 0.03  # the idle timer registered our own input up to 10 ms late in 399 samples

bus = Gio.bus_get_sync(Gio.BusType.SESSION)
ctx = GLib.MainContext.default()


class Stop(Exception):
    """The pipe closed or GNOME ended the session."""


class Refused(Exception):
    """The request was not carried out in full; the text says why."""


class Takeover(Exception):
    """Brandon touched the keyboard, touchpad or mouse."""


def hardware_events():
    """Interrupts from the built-in keyboard and touchpad. Injected input does not raise these."""
    total = 0
    with open("/proc/interrupts") as f:
        for line in f:
            if "i8042" in line or "SYNA" in line:
                total += sum(int(n) for n in line.split()[1:] if n.isdigit())
    return total


def call(name, path, iface, method, sig=None, *args):
    body = GLib.Variant(sig, args) if sig else None
    return bus.call_sync(name, path, iface, method, body, None, 0, 5000, None).unpack()


def number(text, low, high):
    value = float(text)
    if not low <= value <= high:
        raise ValueError(f"{text} is outside {low} to {high}")
    return value


def keysym(name):
    value = Gdk.keyval_from_name(KEYS.get(name.lower(), name))
    if value in (0, Gdk.KEY_VoidSymbol):
        raise ValueError(f"unknown key: {name}")
    return value


def thin_only(old, new, stride):
    """True if only a few pixel columns changed.

    GTK fades text cursors and scrollbars for seconds, which must not look like the app still working.
    """
    seen = 0  # XOR of every changed row, so set bits mark the changed columns
    for i in range(0, len(new), stride):
        a, b = old[i:i + stride], new[i:i + stride]
        if a != b:
            bits = seen | int.from_bytes(a, "little") ^ int.from_bytes(b, "little")
            if bits != seen:
                seen = bits
                if sum(map(bool, memoryview(seen.to_bytes(stride, "little")).cast("I"))) > THIN:
                    return False
    return True


class Desktop:
    def __init__(self):
        self.closed = False
        self.frame = None  # (BGRx pixels, when they last changed visibly, caps)
        self.held = []  # undo calls for keys and buttons that are down
        self.moved = self.typed = False
        self.last_input = 0.0
        self.watch = None  # (start time, hardware events) while a batch may be interrupted
        self.pipe = None
        self.encoded = None  # (pixels, size, JPEG) of the last encode
        self.session = call(RD, "/org/gnome/Mutter/RemoteDesktop", RD, "CreateSession")[0]
        bus.signal_subscribe(RD, RD + ".Session", "Closed", self.session, None, 0,
                             lambda *a: setattr(self, "closed", True))
        sid = call(RD, self.session, "org.freedesktop.DBus.Properties", "Get", "(ss)",
                   RD + ".Session", "SessionId")[0]
        cast = call(SC, "/org/gnome/Mutter/ScreenCast", SC, "CreateSession", "(a{sv})",
                    {"remote-desktop-session-id": GLib.Variant("s", sid)})[0]
        self.stream = call(SC, cast, SC + ".Session", "RecordMonitor", "(sa{sv})", "",
                           {"cursor-mode": GLib.Variant("u", 1)})[0]
        node = []
        bus.signal_subscribe(SC, SC + ".Stream", "PipeWireStreamAdded", self.stream, None, 0,
                             lambda *a: node.append(a[5].unpack()[0]))
        self.rd("Start")
        self.until(lambda: node, 5, "the screen capture did not start")
        self.pipe = Gst.parse_launch(
            f"pipewiresrc path={node[0]} always-copy=true ! video/x-raw,max-framerate=60/1 "
            "! videoconvert ! video/x-raw,format=BGRx "
            "! appsink name=out sync=false max-buffers=1 drop=true emit-signals=true")
        self.pipe.get_by_name("out").connect("new-sample", self.on_frame)
        self.pipe.set_state(Gst.State.PLAYING)
        self.until(lambda: self.frame, 5, "no frame arrived; the screen may be off")
        caps = self.frame[2].get_structure(0)
        self.width, self.height = caps.get_value("width"), caps.get_value("height")

    def on_frame(self, sink):
        sample = sink.emit("pull-sample")
        buf = sample.get_buffer()
        pixels = buf.extract_dup(0, buf.get_size())
        # Mutter also sends frames where nothing changed, which must not delay settle().
        if self.frame and pixels == self.frame[0]:
            return Gst.FlowReturn.OK
        when = time.monotonic()
        if self.frame and len(pixels) == len(self.frame[0]):
            height = sample.get_caps().get_structure(0).get_value("height")
            if thin_only(self.frame[0], pixels, len(pixels) // height):
                when = self.frame[1]
        self.frame = pixels, when, sample.get_caps()
        return Gst.FlowReturn.OK

    def rd(self, method, sig=None, *args):
        return call(RD, self.session, RD + ".Session", method, sig, *args)

    def pause(self, seconds):
        end = time.monotonic() + seconds
        while True:
            while ctx.iteration(False):
                pass
            if self.closed or pipe_closed or self.pipe and self.pipe.get_bus().pop_filtered(
                    Gst.MessageType.ERROR | Gst.MessageType.EOS):
                raise Stop
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.004))

    def until(self, test, seconds, message):
        end = time.monotonic() + seconds
        while not test():
            if time.monotonic() > end:
                raise Refused(message)
            self.pause(0.01)

    def person_active(self):
        """Seconds since someone else's input, or None if the last input was ours."""
        idle = call(IDLE, "/org/gnome/Mutter/IdleMonitor/Core", IDLE, "GetIdletime")[0] / 1000
        return idle if idle < time.monotonic() - self.last_input - LAG else None

    def guard(self):
        """Called before every injected event, so a takeover stops a batch partway through."""
        if self.watch is None:
            return
        begin, events = self.watch
        active = self.person_active()
        if hardware_events() != events or active is not None and active < time.monotonic() - begin:
            raise Takeover

    # Input. Every press records how to undo it, so a failure cannot leave a key down.

    def send(self, method, sig, *args):
        self.rd(method, sig, *args)
        self.last_input = time.monotonic()

    def down(self, method, sig, code):
        if not self.held:
            self.guard()
        self.held.append((method, sig, code))
        self.send(method, sig, code, True)

    def up(self):
        method, sig, code = self.held.pop()
        self.send(method, sig, code, False)

    def release(self):
        while self.held:
            try:
                self.up()
            except GLib.Error:
                pass

    def move(self, x, y, pause=0.03):
        self.guard()
        if not self.moved:
            # GNOME 50 loses the first click of a session unless the pointer has moved twice.
            self.moved = True
            self.send("NotifyPointerMotionAbsolute", "(sdd)", self.stream, abs(x - 2), y)
            self.pause(0.08)
        self.send("NotifyPointerMotionAbsolute", "(sdd)", self.stream, x, y)
        self.pause(pause)

    def click(self, x, y, code, count):
        self.move(x, y, CLICK_PAUSE)
        for _ in range(count):
            self.down("NotifyPointerButton", "(ib)", code)
            self.pause(CLICK_PAUSE)
            self.up()
            self.pause(CLICK_PAUSE)

    def drag(self, x1, y1, x2, y2):
        self.move(x1, y1)
        self.down("NotifyPointerButton", "(ib)", BUTTONS["left"])
        self.pause(0.05)
        for i in range(1, 11):
            self.move(x1 + (x2 - x1) * i / 10, y1 + (y2 - y1) * i / 10)
        self.up()

    def press(self, *syms):
        if not self.typed:
            # GNOME 50 also loses the first key of a session, so spend it on a bare Shift.
            self.typed = True
            self.press(Gdk.KEY_Shift_L)
            self.pause(0.08)
        for s in syms:
            self.down("NotifyKeyboardKeysym", "(ub)", s)
        for _ in syms:
            self.up()
        self.pause(0.001)

    def type(self, syms):
        for i, s in enumerate(syms):
            if i % 20 == 19:
                self.pause(0.045)  # a gap in our own input, so the idle timer can show Brandon's
            self.press(s)

    def scroll(self, steps):
        for _ in range(abs(steps)):
            self.guard()
            self.send("NotifyPointerAxisDiscrete", "(ui)", 0, 1 if steps > 0 else -1)
            self.pause(0.015)

    def size(self, width=None):
        """The screenshot's size. A width below the screen's scales it down."""
        if not width or width >= self.width:
            return self.width, self.height
        return int(width), round(self.height * width / self.width)

    def parse(self, action, width=None):
        """Turn one action into a call, so a bad argument is caught before anything runs.

        Coordinates are pixels of the screenshot.
        """
        name, *a = action
        w, h = self.size(width)
        x = lambda t: number(t, 0, w - 1) * self.width / w
        y = lambda t: number(t, 0, h - 1) * self.height / h
        if name == "move" and len(a) == 2:
            return self.move, (x(a[0]), y(a[1]))
        if name == "click" and 2 <= len(a) <= 4:
            button = a[2] if len(a) > 2 else "left"
            if button not in BUTTONS:
                raise ValueError(f"unknown button: {button}")
            count = int(number(a[3], 1, 3)) if len(a) > 3 else 1
            return self.click, (x(a[0]), y(a[1]), BUTTONS[button], count)
        if name == "drag" and len(a) == 4:
            return self.drag, (x(a[0]), y(a[1]), x(a[2]), y(a[3]))
        if name == "key" and len(a) == 1:
            return self.press, [keysym(k) for k in a[0].split("+")]
        if name == "type" and len(a) == 1:
            return self.type, ([Gdk.KEY_Return if c == "\n" else Gdk.unicode_to_keyval(ord(c))
                                for c in a[0]],)
        if name == "scroll" and len(a) == 1:
            return self.scroll, (int(number(a[0], -50, 50)),)
        if name == "wait" and len(a) == 1:
            return self.pause, (number(a[0], 0, 30),)
        raise ValueError("bad action: " + " ".join(map(str, action)))

    def settle(self, start, width):
        """Wait until the screen has reacted to the last input and stopped changing.

        The JPEG is encoded during the quiet wait, and thrown away if the screen changes again.
        """
        encoded = None
        while True:
            when = self.frame[1]
            changed = when > start
            if changed and when != encoded and time.monotonic() - when >= ENCODE_AFTER:
                self.jpeg(width)
                encoded = when
            now = time.monotonic()
            if now - start >= SETTLE_MAX or now - start >= SETTLE_MIN and (
                    now - self.frame[1] >= QUIET if changed else now - start >= SETTLE_NO_CHANGE):
                return
            self.pause(0.005)

    def appear(self, start, patience):
        """Wait for a window that was just asked for to show up and hold still. Returns whether it did."""
        old, shown, checked = self.frame[0], False, 0
        while time.monotonic() - start < (patience + 1 if shown else patience):
            pixels, when, _ = self.frame
            if not shown and when != checked:
                checked, row = when, len(pixels) // self.height
                # Pilot's own bar and the top panel change too, but cover fewer rows than a window.
                shown = sum(old[i:i + row] != pixels[i:i + row] for i in range(0, len(pixels), row)) > WINDOW_ROWS
            if shown and time.monotonic() - when >= OPEN_QUIET:
                break
            self.pause(0.01)
        return shown

    def run(self, actions, force, width=None, wait="settle", patience=0):
        """Carry out the actions. Returns None, or the reason it stopped early."""
        if call("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver", "GetActive")[0]:
            raise Refused("the laptop is locked")
        try:
            steps = [self.parse(a, width) for a in actions]
        except (ValueError, TypeError) as e:
            raise Refused(f"{e}; nothing was sent")
        problem, begin, n = None, time.monotonic(), 0
        self.watch = None if force else (begin, hardware_events())
        try:
            active = self.person_active()
            if steps and not force and active is not None and active < TAKEOVER:
                raise Takeover
            for n, (step, args) in enumerate(steps):
                self.pause(0)
                step(*args)
        except Takeover:
            problem = f"Brandon is using the laptop; stopped at action {n + 1} of {len(steps)}"
        finally:
            self.watch = None
            self.release()
        if wait == "open":
            problem = None if self.appear(begin, patience or OPEN_NO_CHANGE) else "no window appeared"
        elif steps and wait == "settle":
            self.settle(max(self.last_input, begin), width)
        else:
            self.pause(0)
        return problem

    def jpeg(self, width=None):
        """The newest frame as JPEG bytes, its size, and how old it is. Encoded once per frame."""
        pixels, when, caps = self.frame
        size = self.size(width)
        if not self.encoded or self.encoded[0] is not pixels or self.encoded[1] != size:
            mode = caps.get_structure(0)
            if (mode.get_value("width"), mode.get_value("height")) != (self.width, self.height):
                raise Stop  # the display mode changed; the next call opens a new session
            image = Image.frombuffer("RGB", (self.width, self.height), pixels, "raw", "BGRX",
                                     len(pixels) // self.height, 1)
            if size != image.size:
                image = image.resize(size, Image.BILINEAR)
            out = io.BytesIO()
            image.save(out, "JPEG", quality=80)
            self.encoded = pixels, size, out.getvalue()
        return self.encoded[2], size, time.monotonic() - when

    def close(self):
        self.release()
        if self.pipe:
            self.pipe.set_state(Gst.State.NULL)
        try:
            self.rd("Stop")
        except GLib.Error:
            pass


pipe_closed = False
pending = b""


def on_stdin(fd, condition):
    global pipe_closed, pending
    data = os.read(fd, 65536)
    pending += data
    pipe_closed = pipe_closed or not data
    return bool(data)


def reply(header, body=b""):
    header["size"] = len(body)
    sys.stdout.buffer.write(json.dumps(header).encode() + b"\n" + body)
    sys.stdout.buffer.flush()


def serve():
    global pending
    Gst.init(None)
    GLibUnix.fd_add_full(0, 0, GLib.IO_IN | GLib.IO_HUP, on_stdin)
    desk = None
    expired = []
    try:
        desk = Desktop()
        reply({"ready": True})
        timer = GLib.timeout_add_seconds(IDLE_EXIT, lambda: expired.append(1))
        while not (pipe_closed or desk.closed or expired):
            if b"\n" not in pending:
                ctx.iteration(True)
                continue
            GLib.source_remove(timer)
            line, pending = pending.split(b"\n", 1)
            request = json.loads(line)
            begin = time.monotonic()
            try:
                width = request.get("width")
                wait = request.get("wait", "settle")
                problem = desk.run(request["actions"], request.get("force", False), width, wait,
                                   request.get("patience", 0))
                body, size, age = (b"", desk.size(width), 0) if wait == "none" else desk.jpeg(width)
                reply({"problem": problem, "parts": [[0, 0, len(body)]], "screen": size,
                       "scale": desk.width / size[0], "age": round(age, 2),
                       "took": round(time.monotonic() - begin, 3)}, body)
            except Refused as e:
                reply({"error": str(e)})
            timer = GLib.timeout_add_seconds(IDLE_EXIT, lambda: expired.append(1))
    except Stop:
        pass
    except (Refused, GLib.Error) as e:
        reply({"error": str(e)})
    finally:
        if desk:
            desk.close()


serve()
