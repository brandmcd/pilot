"""Pilot's window: a small bar that stays above other windows, an approval card and a pointer ring.

It runs through XWayland because GNOME does not let a native Wayland window place itself or stay on
top. The bar never takes keyboard focus, so what Claude types goes to the app underneath. Only the
"type instead" box takes focus, and hiding it gives focus back.
"""
import math
import os
import threading
import time

os.environ["GDK_BACKEND"] = "x11"
import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango

del os.environ["GDK_BACKEND"]  # GTK has connected by now, and apps Pilot opens must not inherit it

CSS = b"""
.pilot { background: #202124; border: 1px solid #4a4d52; border-radius: 14px; }
.pilot label { color: #f3f3f1; font-size: 14px; }
.pilot .you { color: #c2c6cb; font-size: 13px; }
.pilot button { background: transparent; border: none; box-shadow: none; padding: 6px; border-radius: 8px;
  color: #d5d7da; -gtk-icon-shadow: none; text-shadow: none; min-width: 20px; min-height: 20px; }
.pilot button:hover { background: #35373b; }
.pilot button.destructive-action { background: #b3261e; color: white; }
.pilot button.off { color: #ff8f7d; }
.pilot button.allow { background: #f3f3f1; padding: 8px 18px; }
.pilot button.allow label { color: #202124; font-weight: 600; }
.pilot button.deny { background: #35373b; padding: 8px 18px; }
.pilot entry { background: #2b2d31; color: #f3f3f1; border: 1px solid #5b5f66; border-radius: 8px;
  padding: 8px 10px; caret-color: #f3f3f1; box-shadow: none; }
"""
WIDTH, MARGIN = 430, 24


def installed_apps():
    return {a.get_display_name(): a for a in Gio.AppInfo.get_all() if a.should_show()}


class Bar:
    def __init__(self, app):
        self.app = app
        self.level = 0.0
        self.still = False  # no animation, so Pilot can tell when the screen has stopped changing
        self.shown = ""
        self.spot = None  # the bottom right corner, once he has dragged the bar
        self.grip = None  # how far the pointer is from that corner during a drag
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 700)

        self.window = self.make_window()
        self.window.set_title("Pilot")
        self.window.connect("button-press-event", self.pressed)
        self.window.connect("motion-notify-event", self.dragged)
        self.window.connect("size-allocate", lambda *a: self.place())
        self.window.connect("delete-event", lambda *a: app.quit() or True)
        rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        rows.get_style_context().add_class("pilot")
        self.window.add(rows)

        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=14)
        title = Gtk.Label(label="Allow this?", xalign=0)
        title.get_style_context().add_class("you")
        self.what = self.words(500)
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                    max_content_height=340)
        scroll.add(self.what)
        buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        for label, kind, allowed in (("Don't allow", "deny", False), ("Allow", "allow", True)):
            b = Gtk.Button(label=label)
            b.get_style_context().add_class(kind)
            b.connect("clicked", lambda _, a=allowed: app.decide(a))
            buttons.add(b)
        for w in (title, scroll, buttons):
            self.card.add(w)
        rows.add(self.card)

        row = Gtk.Box(spacing=2, margin=8)
        rows.add(row)
        self.dot = Gtk.DrawingArea(width_request=30, height_request=30, valign=Gtk.Align.CENTER)
        self.dot.connect("draw", self.draw_dot)
        row.pack_start(self.dot, False, False, 4)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER)
        self.you, self.reply = self.words(2), self.words(500)
        self.you.get_style_context().add_class("you")
        column.add(self.you)
        self.replies = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True,
                                          max_content_height=220)
        self.replies.add(self.reply)
        column.add(self.replies)
        row.pack_start(column, True, True, 4)
        self.mic = self.button(row, "microphone-sensitivity-high-symbolic", "Mute", self.flip_mic)
        self.sound = self.button(row, "audio-volume-high-symbolic", "Stop speaking replies",
                                 lambda: app.speak(not app.settings.get("voice", True)))
        self.button(row, "input-keyboard-symbolic", "Type instead", self.open_entry)
        self.stop = self.button(row, "media-playback-stop-symbolic", "Stop this task", app.halt, signal="pressed")
        self.stop.get_style_context().add_class("destructive-action")
        self.button(row, "view-more-symbolic", "Model and microphone", self.open_menu)
        self.button(row, "window-close-symbolic", "Close Pilot", app.quit)

        self.typing = self.make_window(focus=True)
        self.entry = Gtk.Entry(placeholder_text="Tell Pilot what to do", width_request=WIDTH - 30, margin=10)
        self.entry.connect("activate", self.typed)
        self.typing.connect("key-press-event", lambda w, e: e.keyval == Gdk.KEY_Escape and w.hide())
        box = Gtk.Box()
        box.get_style_context().add_class("pilot")
        box.add(self.entry)
        self.typing.add(box)

        rows.show_all()
        self.card.hide()
        self.you.hide()
        self.window.show()
        GLib.timeout_add(80, self.tick)
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        saver = "org.gnome.ScreenSaver"
        bus.signal_subscribe(saver, saver, "ActiveChanged", "/org/gnome/ScreenSaver", None, 0,
                             lambda *args: app.screen_lock(args[5].unpack()[0]))

    def make_window(self, focus=False):
        # GNOME does not manage popup windows, so clicking one leaves focus where it was.
        w = Gtk.Window(type=Gtk.WindowType.TOPLEVEL if focus else Gtk.WindowType.POPUP,
                       decorated=False, resizable=False, skip_taskbar_hint=True, skip_pager_hint=True,
                       app_paintable=True, type_hint=Gdk.WindowTypeHint.UTILITY)
        w.set_keep_above(True)
        w.stick()
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON1_MOTION_MASK)
        return w

    def words(self, lines):
        return Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, lines=lines,
                         ellipsize=Pango.EllipsizeMode.NONE if lines > 9 else Pango.EllipsizeMode.END,
                         width_chars=30, max_width_chars=30)

    def button(self, row, icon, tip, action, signal="clicked"):
        b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
        b.set_tooltip_text(tip)
        b.set_valign(Gtk.Align.CENTER)
        b.connect(signal, lambda _: action())
        row.pack_start(b, False, False, 0)
        return b

    # Position

    def area(self):
        display = Gdk.Display.get_default()
        return (display.get_primary_monitor() or display.get_monitor(0)).get_workarea()

    def place(self):
        """Keep the bottom right corner fixed, so the bar grows upward."""
        w, h = self.window.get_size()
        if self.spot is None:
            a = self.area()
            self.spot = (a.x + a.width - MARGIN, a.y + a.height - MARGIN)
        self.window.move(self.spot[0] - w, max(0, self.spot[1] - h))

    def pressed(self, _, event):
        self.grip = (self.spot[0] - event.x_root, self.spot[1] - event.y_root)

    def dragged(self, _, event):
        if not event.state & Gdk.ModifierType.BUTTON1_MASK:
            self.grip = None  # the button is up, so this is only the pointer passing over
        if self.grip:
            a, (w, h) = self.area(), self.window.get_size()
            self.spot = (max(a.x + w, min(a.x + a.width, int(event.x_root + self.grip[0]))),
                         max(a.y + h, min(a.y + a.height, int(event.y_root + self.grip[1]))))
            self.place()

    # Contents

    def later(self, function, *args):
        GLib.idle_add(lambda: function(*args) and False)

    def show_words(self, words, you):
        if you is not None:
            self.you.set_text(you)
            self.you.show()
        if words is not None:
            self.shown = words
            self.reply.set_text(words)
            width = self.reply.get_allocated_width()
            if width > 1:
                height = self.reply.get_preferred_height_for_width(width).natural_height
                self.replies.set_min_content_height(min(height, 220))
            self.replies.get_vadjustment().set_value(0)
        self.refresh()

    def refresh(self):
        on = self.app.ears.on
        self.mic.get_image().set_from_icon_name(
            "microphone-sensitivity-high-symbolic" if on else "microphone-sensitivity-muted-symbolic",
            Gtk.IconSize.BUTTON)
        self.mic.set_tooltip_text("Mute" if on else "Turn the microphone on")
        style = self.mic.get_style_context()
        (style.remove_class if on else style.add_class)("off")
        voice = self.app.settings.get("voice", True)
        self.sound.get_image().set_from_icon_name(
            "audio-volume-high-symbolic" if voice else "audio-volume-muted-symbolic", Gtk.IconSize.BUTTON)
        self.sound.set_tooltip_text("Stop speaking replies" if voice else "Speak replies")
        style = self.sound.get_style_context()
        (style.remove_class if voice else style.add_class)("off")
        self.stop.set_visible(self.app.busy)

    def tick(self):
        if not self.still:
            self.dot.queue_draw()
        return True

    def draw_dot(self, _, c):
        """Three bars that follow the voice, or a turning arc while Claude works."""
        app = self.app
        if app.busy and not app.halted and not app.ears.speaking:
            c.set_source_rgb(0.55, 0.78, 1)
            c.set_line_width(3)
            t = time.monotonic() * 4
            c.arc(15, 15, 9, t, t + 4.2)
            return c.stroke()
        c.set_source_rgb(*((0.56, 0.85, 0.63) if app.ears.on else (0.45, 0.46, 0.48)))
        size = min(1, self.level * 9) if app.ears.on else 0
        for i, share in enumerate((0.6, 1, 0.7)):
            h = 5 + 17 * size * share
            c.rectangle(6 + 7 * i, 15 - h / 2, 4, h)
        c.fill()

    def flip_mic(self):
        if self.app.ears.vad is None:
            return
        self.app.mic(not self.app.ears.on)
        self.show_words("Listening" if self.app.ears.on else "Muted", None)

    def open_menu(self):
        self.menu = Gtk.Menu()
        for model, label in self.app.models().items():
            item = Gtk.CheckMenuItem(label=label, active=model == self.app.model, draw_as_radio=True)
            item.connect("activate", lambda _, m=model: self.app.choose(m))
            self.menu.add(item)
        self.menu.add(Gtk.SeparatorMenuItem())
        now = self.app.ears.source()
        for name, label in self.app.ears.found.items():
            item = Gtk.CheckMenuItem(label=label, active=name == now, draw_as_radio=True)
            item.connect("activate", lambda _, n=name: self.app.choose_mic(n))
            self.menu.add(item)
        self.menu.show_all()
        self.menu.popup_at_pointer(None)

    def open_entry(self):
        (x, y), (w, _) = self.window.get_position(), self.window.get_size()
        self.typing.show_all()
        self.typing.move(x + w - self.typing.get_size()[0], y - self.typing.get_size()[1] - 8)
        self.typing.present_with_time(Gtk.get_current_event_time())
        self.entry.grab_focus()

    def typed(self, _):
        words = self.entry.get_text().strip()
        self.entry.set_text("")
        self.typing.hide()
        if words:
            self.app.instruct(words)

    def open_card(self, action):
        if self.app.approval:
            self.what.set_text(action)
            self.card.show()
            self.show_words("Waiting for your click", None)

    def close_card(self):
        self.card.hide()
        if self.app.busy and self.shown == "Waiting for your click":
            self.show_words("Working", None)

    # Called from other threads

    def passable(self, on):
        """Let clicks through everywhere except Stop while Pilot acts. Waits until it has taken effect."""
        done = threading.Event()
        blocked = False

        def change():
            nonlocal blocked
            if on and (self.typing.get_visible() or self.card.get_visible()):
                blocked = True
                done.set()
                return
            region = None
            if on:
                # The button may still be waiting for its first allocation.
                self.window.check_resize()
                x, y = self.stop.translate_coordinates(self.window, 0, 0)
                region = cairo.Region(cairo.RectangleInt(x, y, self.stop.get_allocated_width(),
                                                         self.stop.get_allocated_height()))
            self.window.input_shape_combine_region(region)
            Gdk.Display.get_default().sync()
            done.set()
        self.later(change)
        if not done.wait(2) and on:
            raise RuntimeError("Pilot is not responding. No input sent.")
        if blocked:
            raise RuntimeError("Waiting for Brandon to finish typing. No input sent.")

    def launch(self, info, turn):
        def go():
            context = Gdk.Display.get_default().get_app_launch_context()
            context.set_timestamp(Gdk.CURRENT_TIME)
            with self.app.state:
                if turn is self.app.turn and not self.app.interrupted():
                    info.launch([], context)
        self.later(go)

    def ring(self, x, y, label):
        w = Gtk.Window(type=Gtk.WindowType.POPUP, app_paintable=True)
        w.set_visual(w.get_screen().get_rgba_visual())
        width, height = 300, 120

        def draw(_, c):
            c.set_operator(cairo.OPERATOR_CLEAR)
            c.paint()
            c.set_operator(cairo.OPERATOR_OVER)
            for color, line in (((1, 1, 1), 8), ((0.86, 0.2, 0.13), 4)):
                c.set_source_rgb(*color)
                c.set_line_width(line)
                c.arc(width / 2, 40, 28, 0, 2 * math.pi)
                c.stroke()
            if label:
                c.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                c.set_font_size(15)
                size = c.text_extents(label[:34])
                left = (width - size.width) / 2
                c.set_source_rgb(0.13, 0.13, 0.14)
                c.rectangle(left - 8, 80, size.width + 16, 28)
                c.fill()
                c.set_source_rgb(1, 1, 1)
                c.move_to(left, 99)
                c.show_text(label[:34])
        w.connect("draw", draw)
        w.set_default_size(width, height)
        w.move(int(x - width / 2), int(y - 40))
        w.show()
        w.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
        GLib.timeout_add(6000, w.destroy)

    def run(self):
        Gtk.main()

    def quit(self):
        self.window.hide()
        self.typing.hide()
        Gtk.main_quit()
