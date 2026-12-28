#!/usr/bin/env python3
import os
import shutil
import subprocess
import sys
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf, Gio, GLib, Pango

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell
except (ValueError, ImportError):
    GtkLayerShell = None

THEMES = {
    "light": ("rgba(245,245,250,0.62)", "rgba(255,255,255,0.75)", "#1d1d1f", "#2a65d9"),
    "dark": ("rgba(12,12,16,0.66)", "rgba(255,255,255,0.22)", "#f5f5f7", "#2a65d9"),
    "blue": ("rgba(10,22,50,0.66)", "rgba(120,170,255,0.35)", "#f0f5ff", "#2a65d9"),
    "purple": ("rgba(30,14,52,0.66)", "rgba(190,150,255,0.35)", "#f7f1ff", "#7c46d6"),
    "green": ("rgba(8,34,24,0.66)", "rgba(120,230,180,0.30)", "#effcf5", "#1d8a5b"),
    "red": ("rgba(46,12,18,0.66)", "rgba(255,140,155,0.32)", "#fff1f2", "#c93a4f"),
    "neon": ("rgba(20,26,48,0.72)", "rgba(0,229,255,0.65)", "#ecf0ff", "#966eff"),
}


def theme():
    try:
        with open(os.path.join(GLib.get_user_config_dir(), "lshell", "spotlight_theme")) as f:
            return THEMES[f.read().strip()]
    except (OSError, KeyError):
        return THEMES["light"]


CSS = """
* { font-family: Inter, "SF Pro Text", Cantarell, sans-serif; font-size: 15px; outline-width: 0; text-shadow: none; -gtk-icon-shadow: none; }
window { background: transparent; }
.glass { background: {glass}; border: 1px solid {edge}; color: {text}; }
.pill, .round { border-radius: 26px; min-height: 50px; }
.pill { padding: 0 16px; }
.round { min-width: 50px; padding: 0; box-shadow: none; transition: all 220ms ease; }
.round:hover { background: shade({glass}, 1.35); }
entry { background: transparent; border: none; box-shadow: none; color: {text}; caret-color: {text}; font-size: 18px; }
.results { border-radius: 22px; padding: 8px; }
scrolledwindow, viewport, list, row { background-color: transparent; background-image: none; }
row { border-radius: 12px; padding: 7px 10px; transition: all 160ms ease; }
row label { color: {text}; }
row:selected { background: {accent}; }
row:selected label { color: white; }
"""

GLYPHS = {
    "search": '<circle cx="10" cy="10" r="6"/><path d="M14.5 14.5L20 20"/>',
    "apps": '<path d="M7 19L13 6M17 19L10 6M4 15h16"/>',
    "files": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "actions": '<path d="M12 4l8 4-8 4-8-4zM4 13l8 4 8-4"/>',
    "clip": '<rect x="6" y="5" width="12" height="16" rx="2"/><path d="M9 5V3h6v2M9 11h6M9 15h6"/>',
}

ACTIONS = [
    ("Заблокировать экран", "system-lock-screen", ["swaylock"]),
    ("Сон", "weather-clear-night", ["systemctl", "suspend"]),
    ("Перезагрузить", "system-reboot", ["systemctl", "reboot"]),
    ("Выключить", "system-shutdown", ["systemctl", "poweroff"]),
    ("Выйти из Sway", "system-log-out", ["swaymsg", "exit"]),
    ("Настройки lshell", "preferences-system", ["python3", os.path.expanduser("~/.config/lshell.py")]),
]


def glyph(key, color=None, size=22):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color or theme()[2]}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{GLYPHS[key]}</svg>')
    loader = GdkPixbuf.PixbufLoader()
    loader.write(svg.encode())
    loader.close()
    return Gtk.Image.new_from_pixbuf(loader.get_pixbuf())


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def spawn(command):
    try:
        subprocess.Popen(command, start_new_session=True)
    except OSError as e:
        print(e, file=sys.stderr)


def find_files():
    home, found = os.path.expanduser("~"), []
    for root, dirs, files in os.walk(home):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        if root[len(home):].count(os.sep) >= 3:
            dirs[:] = []
        found += [os.path.join(root, n) for n in dirs + files if not n.startswith(".")]
        if len(found) > 20000:
            break
    return found


class Spotlight(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Spotlight")
        self.mode, self.files, self.buttons = None, None, {}
        self.tokens, self.closing = {}, False
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        self.set_decorated(False)
        self.set_resizable(False)
        if GtkLayerShell and GtkLayerShell.is_supported():
            self.layer()

        self.entry = Gtk.Entry(placeholder_text="Spotlight Search", has_frame=False)
        self.entry.connect("changed", lambda *_: self.refresh())
        self.entry.connect("activate", lambda *_: self.run(self.list.get_selected_row()))
        pill = styled(Gtk.Box(spacing=8), "glass", "pill")
        pill.pack_start(glyph("search"), False, False, 0)
        pill.pack_start(self.entry, True, True, 0)
        top = Gtk.Box(spacing=8)
        top.pack_start(pill, True, True, 0)
        for key in ("apps", "files", "actions", "clip"):
            b = styled(Gtk.Button(), "glass", "round")
            b.add(glyph(key))
            b.connect("clicked", lambda _, k=key: self.set_mode(k))
            top.pack_start(b, False, False, 0)
            self.buttons[key] = b

        self.top, self.white = top, {key: glyph(key, "white").get_pixbuf() for key in self.buttons}
        self.spot, self.alpha, self.spot_token = 0, 0, 0
        top.connect_after("draw", self.draw_spot)

        self.list = Gtk.ListBox(activate_on_single_click=True)
        self.list.connect("row-activated", lambda _, row: self.run(row))
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.set_min_content_height(360)
        self.scroll.add(self.list)
        self.results = styled(Gtk.Box(), "glass", "results")
        self.results.pack_start(self.scroll, True, True, 0)

        self.reveal = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=240)
        self.reveal.add(self.results)
        self.reveal.connect("notify::child-revealed", lambda *_: self.resize(1, 1))

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_size_request(640, -1)
        root.pack_start(top, False, False, 0)
        root.pack_start(self.reveal, False, False, 0)
        self.add(root)
        root.show_all()
        self.connect("key-press-event", self.key)
        self.connect("map-event", lambda *_: self.effects())
        self.entry.grab_focus()
        self.root = root
        self.animate(root, 0, 1, 260, 16)

    def animate(self, widget, begin, end, duration, slide=0, done=None):
        token = self.tokens[widget] = self.tokens.get(widget, 0) + 1
        start = GLib.get_monotonic_time()
        widget.set_opacity(begin)

        def step(w, _):
            if token != self.tokens[widget]:
                return False
            t = min(1, (GLib.get_monotonic_time() - start) / (duration * 1000))
            ease = 1 - (1 - t) ** 3 if slide else t * t * (3 - 2 * t)
            value = begin + (end - begin) * ease
            w.set_opacity(value)
            if slide:
                w.set_margin_top(round(slide * (1 - value)))
            if t < 1:
                return True
            if done:
                done()
            return False

        widget.add_tick_callback(step)

    def dismiss(self):
        if self.closing:
            return
        self.closing = True
        app = self.get_application()
        self.animate(self.root, self.root.get_opacity(), 0, 180, 16, app.quit)
        GLib.timeout_add(400, app.quit)

    def layer(self):
        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_namespace(self, "spotlight")
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.TOP, 180)
        if hasattr(GtkLayerShell, "set_keyboard_mode"):
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        else:
            GtkLayerShell.set_keyboard_interactivity(self, True)

    def effects(self):
        if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
            for effect in ("blur enable", "blur_ignore_transparent enable"):
                subprocess.run(["swaymsg", f'layer_effects "spotlight" "{effect}"'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def position(self, button):
        area, base = button.get_allocation(), self.top.get_allocation()
        return area.x - base.x + area.width / 2, area.y - base.y + area.height / 2

    def slide_spot(self):
        self.spot_token += 1
        token, start = self.spot_token, GLib.get_monotonic_time()
        begin_x, begin_alpha = self.spot, self.alpha
        end_x = self.position(self.buttons[self.mode])[0] if self.mode else begin_x
        end_alpha = 1 if self.mode else 0
        if begin_alpha == 0:
            begin_x = end_x

        def step(widget, _):
            if token != self.spot_token:
                return False
            t = min(1, (GLib.get_monotonic_time() - start) / 450000)
            ease = 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2
            self.spot = begin_x + (end_x - begin_x) * ease
            self.alpha = begin_alpha + (end_alpha - begin_alpha) * ease
            widget.queue_draw()
            return t < 1

        self.top.add_tick_callback(step)

    def draw_spot(self, _, cr):
        if self.alpha <= 0:
            return False
        y = self.position(self.buttons["apps"])[1]
        color = Gdk.RGBA()
        color.parse(theme()[3])
        cr.save()
        cr.arc(self.spot, y, 25 * (0.6 + 0.4 * self.alpha), 0, 6.2832)
        cr.clip()
        cr.set_source_rgba(color.red, color.green, color.blue, self.alpha)
        cr.paint()
        for key, b in self.buttons.items():
            x, center = self.position(b)
            image = self.white[key]
            Gdk.cairo_set_source_pixbuf(cr, image, x - image.get_width() / 2, center - image.get_height() / 2)
            cr.paint_with_alpha(self.alpha)
        cr.restore()
        return False

    def set_mode(self, mode):
        self.mode = None if self.mode == mode else mode
        self.slide_spot()
        self.entry.grab_focus_without_selecting()
        if self.reveal.get_reveal_child():
            self.animate(self.scroll, self.scroll.get_opacity(), 0, 200, done=self.swap)
        else:
            self.swap()

    def swap(self):
        self.refresh()
        if self.reveal.get_reveal_child():
            self.animate(self.scroll, 0, 1, 380)

    def items(self, query):
        if self.mode == "files":
            if self.files is None:
                self.files = find_files()
            for path in self.files:
                if query in os.path.basename(path).lower():
                    yield (os.path.basename(path), "folder" if os.path.isdir(path) else "text-x-generic",
                           lambda p=path: spawn(["xdg-open", p]))
        elif self.mode == "actions":
            for name, icon, command in ACTIONS:
                if query in name.lower():
                    yield name, icon, lambda c=command: spawn(c)
        elif self.mode == "clip":
            if not shutil.which("cliphist"):
                yield "Нужны cliphist и wl-clipboard", "dialog-information", lambda: None
                return
            out = subprocess.run(["cliphist", "list"], capture_output=True).stdout
            for line in out.splitlines():
                text = line.decode(errors="replace").split("\t", 1)[-1]
                if query in text.lower():
                    yield text[:80], "edit-paste", lambda raw=line: self.paste(raw)
        else:
            for info in sorted(Gio.AppInfo.get_all(), key=lambda a: a.get_display_name().lower()):
                if info.should_show() and query in info.get_display_name().lower():
                    yield info.get_display_name(), info.get_icon(), lambda a=info: a.launch([], None)

    def paste(self, raw):
        data = subprocess.run(["cliphist", "decode"], input=raw, capture_output=True).stdout
        subprocess.run(["wl-copy"], input=data)

    def refresh(self):
        for child in self.list.get_children():
            child.destroy()
        query = self.entry.get_text().strip().lower()
        if not query and not self.mode:
            self.reveal.set_reveal_child(False)
            return
        for count, (name, icon, action) in enumerate(self.items(query)):
            if count == 40:
                break
            if isinstance(icon, str):
                image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.DND)
            else:
                image = Gtk.Image.new_from_gicon(icon or Gio.ThemedIcon.new("application-x-executable"), Gtk.IconSize.DND)
            image.set_pixel_size(28)
            box = Gtk.Box(spacing=12)
            box.pack_start(image, False, False, 0)
            box.pack_start(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.END), True, True, 0)
            row = Gtk.ListBoxRow()
            row.action = action
            row.add(box)
            self.list.add(row)
        self.scroll.show_all()
        if not self.reveal.get_reveal_child():
            self.scroll.set_opacity(1)
        self.reveal.set_reveal_child(True)
        first = self.list.get_row_at_index(0)
        if first:
            self.list.select_row(first)

    def run(self, row):
        if row and not self.closing:
            row.action()
            self.dismiss()

    def key(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            self.dismiss()
            return True
        if event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
            row = self.list.get_selected_row()
            step = 1 if event.keyval == Gdk.KEY_Down else -1
            target = self.list.get_row_at_index(row.get_index() + step) if row else None
            if target:
                self.list.select_row(target)
                adjust = self.scroll.get_vadjustment()
                height = target.get_allocation().height
                adjust.clamp_page(target.get_allocation().y, target.get_allocation().y + height)
            return True
        return False


def css():
    text = CSS
    for key, value in zip(("glass", "edge", "text", "accent"), theme()):
        text = text.replace("{%s}" % key, value)
    return text


def activate(app):
    if app.get_windows():
        app.get_windows()[0].dismiss()
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(css().encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    Spotlight(app).show()


if __name__ == "__main__":
    application = Gtk.Application(application_id="local.lshell.spotlight")
    application.connect("activate", activate)
    sys.exit(application.run(None))
