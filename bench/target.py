"""A fullscreen window that records the input it receives, one JSON line per event."""
import json
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk

out = open(sys.argv[1], "w", buffering=1)


def note(kind, **what):
    out.write(json.dumps({"kind": kind, "t": time.monotonic(), **what}) + "\n")


def activate(app):
    win = Gtk.ApplicationWindow(application=app, title="bench")
    label = Gtk.Label(wrap=True, hexpand=True, vexpand=True)
    win.set_child(label)
    count = [0]

    def show(words):
        count[0] += 1
        label.set_markup(f"<span size='60000'>{count[0]}\n{GLib.markup_escape_text(words)}</span>")

    def pressed(gesture, n, x, y):
        button = gesture.get_current_button()
        note("press", x=x, y=y, n=n, button=button)
        show(f"press {x:.0f} {y:.0f}")
        if button == 3:
            menu.set_pointing_to(Gdk.Rectangle())
            menu.popup()

    def key(_, value, code, state):
        code = Gdk.keyval_to_unicode(value)
        note("key", name=Gdk.keyval_name(value), char=chr(code) if code else "")
        show(chr(code) if code else Gdk.keyval_name(value))
        if value == Gdk.KEY_F5:  # an app that takes a moment before it redraws
            GLib.timeout_add(200, lambda: show("slow result " * 40))
        return True

    def scrolled(_, dx, dy):
        note("scroll", dy=dy)
        show(f"scroll {dy}")

    click = Gtk.GestureClick(button=0)
    click.connect("pressed", pressed)
    keys = Gtk.EventControllerKey()
    keys.connect("key-pressed", key)
    wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
    wheel.connect("scroll", scrolled)
    for c in (click, keys, wheel):
        win.add_controller(c)
    menu = Gtk.Popover()
    menu.set_child(Gtk.Label(label="menu item\n" * 8))
    menu.set_parent(label)
    menu.set_autohide(False)
    click.connect("released", lambda g, *a: menu.popdown() if g.get_current_button() == 1 else None)
    win.connect("notify::is-active", lambda *a: note("active", on=win.is_active()))
    win.fullscreen()
    win.present()
    GLib.timeout_add(300, lambda: note("ready", w=win.get_width(), h=win.get_height(),
                                       active=win.is_active(), backend=type(win.get_display()).__name__))


app = Gtk.Application(application_id=None)
app.connect("activate", activate)
app.run([])
