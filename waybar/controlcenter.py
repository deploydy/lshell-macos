#!/usr/bin/env python3
import atexit
import glob
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import traceback
import urllib.request

LOG = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
                   "macos-controlcenter.log")


def _setup_log():
    try:
        if sys.stderr is not None and sys.stderr.isatty():
            return
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        f = open(LOG, "w", buffering=1)
        os.dup2(f.fileno(), 2)
        sys.stderr = f
    except Exception:
        pass


def _preload_layer_shell():
    if os.environ.get("CC_REEXEC") == "1" or "gtk-layer-shell" in os.environ.get("LD_PRELOAD", ""):
        return
    patterns = ["/usr/lib*/libgtk-layer-shell.so*", "/usr/lib/*-linux-gnu/libgtk-layer-shell.so*",
                "/usr/local/lib*/libgtk-layer-shell.so*"]
    libs = sorted(p for pat in patterns for p in glob.glob(pat))
    if not libs:
        return
    env = dict(os.environ)
    env["CC_REEXEC"] = "1"
    env["LD_PRELOAD"] = (libs[0] + " " + env.get("LD_PRELOAD", "")).strip()
    os.execve(sys.executable, [sys.executable] + sys.argv, env)


os.environ.setdefault("GDK_BACKEND", "wayland")
_setup_log()
_preload_layer_shell()

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell as LS
except (ValueError, ImportError):
    LS = None


WIFI_POPUP = "kitty --class='python_popup' python3 ~/.config/wifi.py"
BT_POPUP = "blueman-manager"
SOUND_POPUP = "pavucontrol"


ICON_NUDGE = {
    "\uf1eb": (0, 0),
    "\uf293": (0, 0),
    "\uf072": (0, 0),
    "\uf186": (0, 0),
    "\uf011": (0, 0),
    "\uf030": (0, 0),
}

TILE_A = ("\uf011", "Power", "python3 ~/.config/waybar/applemenu.py")
TILE_B = ("\uf030", "Capture", "sh -c 'grim -g \"$(slurp)\" - | wl-copy'")

THEME = "dark"
PANEL_WIDTH = 310
LEFT_W = 156
MARGIN_TOP = 4
MARGIN_RIGHT = 8
BLUR_SWAYFX = True
SHOW_SUBTITLES = False
REFRESH_MS = 1500


PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "macos-controlcenter.pid")
ART_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "macos-cc-art")
STATE_CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
                           "macos-controlcenter-state.json")

PALETTES = {
    "dark": {
        "fg": "#ffffff",
        "fg-dim": "rgba(255, 255, 255, 0.55)",
        "panel": "rgba(30, 30, 34, 0.38)",
        "panel-border": "rgba(255, 255, 255, 0.42)",
        "card": "rgba(255, 255, 255, 0.11)",
        "card-hover": "rgba(255, 255, 255, 0.17)",
        "card-active": "rgba(255, 255, 255, 0.24)",
        "circle": "rgba(255, 255, 255, 0.20)",
        "circle-hover": "rgba(255, 255, 255, 0.30)",
        "accent": "#0a84ff",
        "accent-hover": "#3a9bff",
        "trough": "rgba(255, 255, 255, 0.18)",
        "fill": "#f2f2f7",
        "vol-icon": "rgba(60, 60, 67, 0.80)",
        "mini-hover": "rgba(255, 255, 255, 0.16)",
        "art-bg": "rgba(255, 255, 255, 0.16)",
    },
    "light": {
        "fg": "#1d1d1f",
        "fg-dim": "rgba(29, 29, 31, 0.55)",
        "panel": "rgba(236, 240, 248, 0.45)",
        "panel-border": "rgba(255, 255, 255, 0.90)",
        "card": "rgba(255, 255, 255, 0.58)",
        "card-hover": "rgba(255, 255, 255, 0.80)",
        "card-active": "rgba(255, 255, 255, 0.95)",
        "circle": "rgba(120, 120, 128, 0.50)",
        "circle-hover": "rgba(120, 120, 128, 0.70)",
        "accent": "#0a84ff",
        "accent-hover": "#3a9bff",
        "trough": "rgba(110, 120, 140, 0.28)",
        "fill": "#ffffff",
        "vol-icon": "rgba(60, 60, 67, 0.75)",
        "mini-hover": "rgba(255, 255, 255, 0.65)",
        "art-bg": "rgba(120, 120, 128, 0.35)",
    },
}

CSS_BODY = """
* {
  font-family: "SF Pro Text", "SF Pro Display", "Inter", "Noto Sans",
               "Font Awesome 6 Free", "Symbols Nerd Font", sans-serif;
  font-weight: 600;
  text-shadow: none;
  -gtk-icon-shadow: none;
}
window { background: transparent; }
window.backdrop-win { background-color: rgba(0, 0, 0, 0.001); }

.panelbox { background: none; border: none; }

button {
  background-image: none;
  border: none;
  box-shadow: none;
  padding: 0;
  min-height: 0;
  min-width: 0;
}

.card { background: none; border: none; box-shadow: none; }

.circle {
  min-width: 28px;
  min-height: 28px;
  border-radius: 14px;
  background-color: @circle;
  color: #ffffff;
  font-size: 13px;
}
.circle label, label.circle { padding: 0; margin: 0; }
.glyph { color: #ffffff; font-size: 13px; }
.circle.on { background-color: @accent; }
button.circle:hover { background-color: @circle-hover; }
button.circle.on:hover { background-color: @accent-hover; }

.rowtext { background: transparent; }
.rt-title { font-size: 12px; font-weight: 700; color: @fg; }
.rt-sub   { font-size: 10px; font-weight: 500; color: @fg-dim; }

.tile-title  { font-size: 13px; font-weight: 700; color: @fg; }
.small-title { font-size: 10px; font-weight: 700; color: @fg; }
.small-icon  { font-size: 17px; color: @fg; }

.sect { font-size: 13px; font-weight: 700; color: @fg; }
.vol-icon { font-size: 11px; color: @vol-icon; padding: 0; margin: 0; }

scale { padding: 0; min-height: 22px; }
scale trough {
  min-height: 22px;
  border: none;
  border-radius: 11px;
  background-color: @trough;
}
scale highlight {
  min-height: 22px;
  border: none;
  border-radius: 11px;
  background-color: @fill;
}
scale slider {
  min-width: 22px;
  min-height: 22px;
  margin: 0;
  border: none;
  border-radius: 11px;
  background-color: #ffffff;
  background-image: none;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.40);
}

.art {
  min-width: 40px;
  min-height: 40px;
  border-radius: 7px;
  background-color: @art-bg;
  background-size: cover;
  background-position: center;
  background-repeat: no-repeat;
}
.art-icon { color: rgba(255, 255, 255, 0.9); font-size: 16px; }
.np-title  { font-size: 13px; font-weight: 700; color: @fg; }
.np-artist { font-size: 12px; font-weight: 500; color: @fg-dim; }
.mini {
  min-width: 30px;
  min-height: 30px;
  border-radius: 15px;
  background-color: transparent;
  color: @fg;
  font-size: 14px;
}
.mini:hover { background-color: @mini-hover; }
"""


def build_css():
    pal = PALETTES.get(THEME, PALETTES["dark"])
    head = "".join(f"@define-color {k} {v};\n" for k, v in pal.items())
    return (head + CSS_BODY).encode()


PAL = PALETTES.get(THEME, PALETTES["dark"])
SQ_N = 4.2


def _rgba(css):
    c = Gdk.RGBA()
    c.parse(css)
    return c


def _src(cr, c):
    cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)


def squircle_path(cr, x0, y0, x1, y1, r, n=None):
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    e = 2.0 / (n or SQ_N)
    steps = 14
    cr.new_path()
    cr.move_to(x0 + r, y0)
    cr.line_to(x1 - r, y0)
    cx, cy = x1 - r, y0 + r
    for i in range(1, steps + 1):
        t = math.pi / 2 * i / steps
        cr.line_to(cx + r * math.sin(t) ** e, cy - r * math.cos(t) ** e)
    cr.line_to(x1, y1 - r)
    cx, cy = x1 - r, y1 - r
    for i in range(1, steps + 1):
        t = math.pi / 2 * i / steps
        cr.line_to(cx + r * math.cos(t) ** e, cy + r * math.sin(t) ** e)
    cr.line_to(x0 + r, y1)
    cx, cy = x0 + r, y1 - r
    for i in range(1, steps + 1):
        t = math.pi / 2 * i / steps
        cr.line_to(cx - r * math.sin(t) ** e, cy + r * math.cos(t) ** e)
    cr.line_to(x0, y0 + r)
    cx, cy = x0 + r, y0 + r
    for i in range(1, steps + 1):
        t = math.pi / 2 * i / steps
        cr.line_to(cx - r * math.cos(t) ** e, cy - r * math.sin(t) ** e)
    cr.close_path()


class SqBox(Gtk.Box):

    def __init__(self, radius, fill, border=None, border_w=1.0, n=None, **kw):
        super().__init__(**kw)
        self._r = radius
        self._bw = border_w
        self._n = n
        self._fill = _rgba(fill)
        self._border = _rgba(border) if border else None

    def do_draw(self, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        squircle_path(cr, 0, 0, w, h, self._r, self._n)
        _src(cr, self._fill)
        cr.fill_preserve()
        if self._border is not None:
            o = self._bw / 2
            squircle_path(cr, o, o, w - o, h - o, self._r - o, self._n)
            _src(cr, self._border)
            cr.set_line_width(self._bw)
            cr.stroke()
        else:
            cr.new_path()
        return Gtk.Box.do_draw(self, cr)


class SqButton(Gtk.Button):

    def __init__(self, radius=17, **kw):
        super().__init__(**kw)
        self._r = radius
        self._c = (_rgba(PAL["card"]), _rgba(PAL["card-hover"]), _rgba(PAL["card-active"]))
        self.set_relief(Gtk.ReliefStyle.NONE)

    def do_draw(self, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        flags = self.get_state_flags()
        c = self._c[0]
        if flags & Gtk.StateFlags.ACTIVE:
            c = self._c[2]
        elif flags & Gtk.StateFlags.PRELIGHT:
            c = self._c[1]
        squircle_path(cr, 0, 0, w, h, self._r)
        _src(cr, c)
        cr.fill()
        return Gtk.Button.do_draw(self, cr)


def sh(cmd, timeout=2.0):
    try:
        env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, env=env)
        return r.stdout.strip()
    except Exception:
        return ""


def spawn(cmd):
    subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def single_instance():
    try:
        pid = int(open(PIDFILE).read().strip())
        cmdline = open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="ignore")
        if "controlcenter" in cmdline and pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
            sys.exit(0)
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError, OSError):
        pass
    with open(PIDFILE, "w") as f:
        f.write(str(os.getpid()))
    atexit.register(lambda: os.path.exists(PIDFILE) and os.remove(PIDFILE))


def add_class(w, *names):
    ctx = w.get_style_context()
    for n in names:
        ctx.add_class(n)


def label(text, *classes, xalign=0.0, wrap=False):
    l = Gtk.Label(label=text)
    l.set_xalign(xalign)
    if wrap:
        l.set_line_wrap(True)
    add_class(l, *classes)
    return l


def _rrect(cr, x, y, w, h, r):
    d = math.pi / 180
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -90 * d, 0)
    cr.arc(x + w - r, y + h - r, r, 0, 90 * d)
    cr.arc(x + r, y + h - r, r, 90 * d, 180 * d)
    cr.arc(x + r, y + r, r, 180 * d, 270 * d)
    cr.close_path()


def _ic_wifi(cr):
    d = math.pi / 180
    cx, cy = 12.0, 20.0
    a1, a2 = 225 * d, 315 * d
    cr.move_to(cx, cy)
    cr.arc(cx, cy, 4.6, a1, a2)
    cr.close_path()
    for ri, ro in ((7.0, 10.2), (12.6, 15.8)):
        cr.new_sub_path()
        cr.arc(cx, cy, ro, a1, a2)
        cr.arc_negative(cx, cy, ri, a2, a1)
        cr.close_path()
    cr.fill()


def _ic_bluetooth(cr):
    cr.set_line_width(3.0)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    pts = [(5, 7), (17, 17), (11, 22), (11, 2), (17, 7), (5, 17)]
    cr.move_to(*pts[0])
    for pt in pts[1:]:
        cr.line_to(*pt)
    cr.stroke()


def _ic_plane(cr):
    cr.translate(12, 12)
    cr.rotate(math.radians(45))
    cr.translate(-12, -12)
    cr.move_to(21, 16)
    cr.line_to(21, 14)
    cr.line_to(13, 9)
    cr.line_to(13, 3.5)
    cr.curve_to(13, 2.67, 12.33, 2, 11.5, 2)
    cr.curve_to(10.67, 2, 10, 2.67, 10, 3.5)
    cr.line_to(10, 9)
    cr.line_to(2, 14)
    cr.line_to(2, 16)
    cr.line_to(10, 13.5)
    cr.line_to(10, 19)
    cr.line_to(8, 20.5)
    cr.line_to(8, 22)
    cr.line_to(11.5, 21)
    cr.line_to(15, 22)
    cr.line_to(15, 20.5)
    cr.line_to(13, 19)
    cr.line_to(13, 13.5)
    cr.line_to(21, 16)
    cr.close_path()
    cr.fill()


def _ic_moon(cr):
    c1, r1 = (12.0, 12.0), 9.0
    c2, r2 = (16.5, 7.5), 8.5
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    phi = math.atan2(dy, dx)
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    b1 = math.acos(a / r1)
    b2 = math.acos((d - a) / r2)
    cr.new_sub_path()
    cr.arc(c1[0], c1[1], r1, phi + b1, phi - b1 + 2 * math.pi)
    cr.arc_negative(c2[0], c2[1], r2, phi + math.pi + b2, phi + math.pi - b2)
    cr.close_path()
    cr.fill()


def _ic_power(cr):
    d = math.pi / 180
    cr.set_line_width(2.4)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.new_sub_path()
    cr.arc(12, 13, 7.5, -55 * d, 235 * d)
    cr.stroke()
    cr.move_to(12, 3)
    cr.line_to(12, 12)
    cr.stroke()


def _ic_camera(cr):
    _rrect(cr, 2, 7, 20, 14, 3.2)
    _rrect(cr, 8.2, 4, 7.6, 6, 1.6)
    cr.new_sub_path()
    cr.arc_negative(12, 14, 4.0, 2 * math.pi, 0)
    cr.set_fill_rule(cairo.FILL_RULE_WINDING)
    cr.fill()


def _ic_headphones(cr):
    d = math.pi / 180
    cr.set_line_width(2.3)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.new_sub_path()
    cr.arc(12, 13, 8.5, 180 * d, 360 * d)
    cr.stroke()
    _rrect(cr, 2.5, 13, 5, 8, 2)
    _rrect(cr, 16.5, 13, 5, 8, 2)
    cr.fill()


VEC_ICONS = {
    "\uf1eb": _ic_wifi,
    "\uf293": _ic_bluetooth,
    "\uf072": _ic_plane,
    "\uf186": _ic_moon,
    "\uf011": _ic_power,
    "\uf030": _ic_camera,
    "\uf025": _ic_headphones,
}
_VEC_EXTENTS = {}


def _vec_extents(fn):
    if fn not in _VEC_EXTENTS:
        rec = cairo.RecordingSurface(cairo.CONTENT_ALPHA, None)
        fn(cairo.Context(rec))
        _VEC_EXTENTS[fn] = rec.ink_extents()
    return _VEC_EXTENTS[fn]


_CENTER_CACHE = {}


def _optical_center(layout, ink, k, key):
    if key in _CENTER_CACHE:
        return _CENTER_CACHE[key]
    import cairo
    S = 4
    iw, ih = ink.width / k, ink.height / k
    W, H = int(iw * S) + 8, int(ih * S) + 8
    surf = cairo.ImageSurface(cairo.FORMAT_A8, W, H)
    c = cairo.Context(surf)
    c.scale(S, S)
    c.translate(1 - ink.x / k, 1 - ink.y / k)
    c.move_to(0, 0)
    PangoCairo.show_layout(c, layout)
    surf.flush()
    buf, stride = surf.get_data(), surf.get_stride()
    sx = sy = m = 0
    for y in range(H):
        row = buf[y * stride:y * stride + W]
        for x, a in enumerate(row):
            if a:
                sx += a * x
                sy += a * y
                m += a
    if m:
        lx, ly = sx / m / S - 1, sy / m / S - 1
    else:
        lx, ly = iw / 2, ih / 2
    cx = ink.x / k + (iw / 2 + lx) / 2
    cy = ink.y / k + (ih / 2 + ly) / 2
    _CENTER_CACHE[key] = (cx, cy)
    return cx, cy


class Glyph(Gtk.DrawingArea):

    def __init__(self, text, *classes, fit=None):
        super().__init__()
        self._text = text
        self._fit = fit
        add_class(self, *classes)

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self.queue_draw()

    def do_draw(self, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        ctx = self.get_style_context()
        st = self.get_state_flags()
        fn = VEC_ICONS.get(self._text)
        if fn:
            x0, y0, iw, ih = _vec_extents(fn)
            c = ctx.get_color(st)
            cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
            dx, dy = ICON_NUDGE.get(self._text, (0, 0))
            cr.save()
            cr.translate(w / 2 + dx, h / 2 + dy)
            if self._fit and iw > 0 and ih > 0:
                f = self._fit / max(iw, ih)
                cr.scale(f, f)
            cr.translate(-(x0 + iw / 2), -(y0 + ih / 2))
            fn(cr)
            cr.restore()
            return False
        layout = self.create_pango_layout(self._text)
        layout.set_font_description(ctx.get_font(st))
        ink, _logical = layout.get_extents()
        k = Pango.SCALE
        c = ctx.get_color(st)
        cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        iw, ih = ink.width / k, ink.height / k
        fd = ctx.get_font(st)
        cx, cy = _optical_center(layout, ink, k, (self._text, fd.to_string()))
        dx, dy = ICON_NUDGE.get(self._text, (0, 0))
        cr.save()
        cr.translate(w / 2 + dx, h / 2 + dy)
        if self._fit and iw > 0 and ih > 0:
            f = self._fit / max(iw, ih)
            cr.scale(f, f)
        cr.translate(-cx, -cy)
        cr.move_to(0, 0)
        PangoCairo.show_layout(cr, layout)
        cr.restore()
        return False


def icon_button(glyph, size=28):
    b = Gtk.Button()
    add_class(b, "circle")
    b.set_size_request(size, size)
    b.set_halign(Gtk.Align.CENTER)
    b.set_valign(Gtk.Align.CENTER)
    b.add(Glyph(glyph, "glyph", fit=14))
    return b


def set_on(widget, on):
    ctx = widget.get_style_context()
    if on:
        ctx.add_class("on")
    else:
        ctx.remove_class("on")


def _bar_position():
    import json

    forced = os.environ.get("CC_BAR_POSITION", "").strip().lower()
    if forced in ("top", "bottom", "left", "right"):
        return forced
    base = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
    here = os.path.dirname(os.path.abspath(__file__))
    paths = [os.path.join(base, "waybar", n) for n in ("config", "config.jsonc", "config.json")]
    paths += [os.path.join(here, n) for n in ("config", "config.jsonc", "config.json")]
    for path in paths:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        clean = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/',
                       lambda m: m.group(1) or "", text, flags=re.S)
        clean = re.sub(r",(\s*[}\]])", r"\1", clean)
        try:
            data = json.loads(clean)
            bars = data if isinstance(data, list) else [data]
            for bar in bars:
                if isinstance(bar, dict):
                    pos = str(bar.get("position", "top")).lower()
                    if pos in ("top", "bottom", "left", "right"):
                        return pos
        except ValueError:
            m = re.search(r'"position"\s*:\s*"(top|bottom|left|right)"', clean)
            if m:
                return m.group(1)
    return "top"


def _panel_placement(pos):
    if pos == "bottom":
        return ("BOTTOM", "RIGHT"), {"BOTTOM": MARGIN_TOP, "RIGHT": MARGIN_RIGHT}
    if pos == "left":
        return ("TOP", "LEFT"), {"TOP": MARGIN_RIGHT, "LEFT": MARGIN_TOP}
    if pos == "right":
        return ("TOP", "RIGHT"), {"TOP": MARGIN_RIGHT, "RIGHT": MARGIN_TOP}
    return ("TOP", "RIGHT"), {"TOP": MARGIN_TOP, "RIGHT": MARGIN_RIGHT}


def _read(path):
    with open(path) as f:
        return f.read().strip()


def _t_wifi():
    on = sh("nmcli radio wifi") == "enabled"
    ssid = ""
    if on and SHOW_SUBTITLES:
        for cmd in (
            "nmcli -t -f active,ssid dev wifi list --rescan no | grep '^yes' | head -n1 | cut -d: -f2-",
            "nmcli -t -f type,name connection show --active | grep '^802-11-wireless' | head -n1 | cut -d: -f2-",
            "iwgetid -r",
            "iw dev | awk '/ssid/{ $1=\"\"; sub(/^ /,\"\"); print; exit}'",
        ):
            ssid = sh(cmd).replace("\\:", ":").strip()
            if ssid:
                break
        if not ssid and " dev wl" in sh("ip -4 route get 1.1.1.1"):
            ssid = "Connected"
    return {"wifi_on": on, "wifi_sub": (ssid or "Not Connected") if on else "Off"}


def _t_bt():
    on = "Powered: yes" in sh("bluetoothctl show")
    name = ""
    if on and SHOW_SUBTITLES:
        dev = sh("bluetoothctl devices Connected | head -n1")
        name = dev.split(" ", 2)[2] if dev.count(" ") >= 2 else ""
    return {"bt_on": on, "bt_sub": (name or "On") if on else "Off"}


def _t_air():
    vals = []
    for path in glob.glob("/sys/class/rfkill/rfkill*/soft"):
        try:
            vals.append(_read(path))
        except OSError:
            pass
    if vals:
        on = all(v == "1" for v in vals)
    else:
        total = sh("rfkill list | grep -c 'Soft blocked'")
        blocked = sh("rfkill list | grep -c 'Soft blocked: yes'")
        on = bool(total) and total != "0" and total == blocked
    return {"air_on": on, "air_sub": "On" if on else "Off"}


def _t_dnd():
    return {"dnd": sh("swaync-client -D") == "true"}


def _t_vol():
    m = re.search(r"(\d+)%", sh("pactl get-sink-volume @DEFAULT_SINK@"))
    return {"vol": int(m.group(1)) if m else None}


def _t_mute():
    return {"muted": "yes" in sh("pactl get-sink-mute @DEFAULT_SINK@")}


def _t_bright():
    for d in sorted(glob.glob("/sys/class/backlight/*")):
        try:
            cur, mx = int(_read(d + "/brightness")), int(_read(d + "/max_brightness"))
            if mx > 0:
                return {"bright": round(cur * 100 / mx)}
        except (OSError, ValueError):
            pass
    m = re.search(r"(\d+)%", sh("brightnessctl -m"))
    return {"bright": int(m.group(1)) if m else None}


def _t_player():
    meta = sh("playerctl metadata --format '{{status}}||{{title}}||{{artist}}||{{mpris:artUrl}}'")
    return {"meta": meta.split("||") if meta else None}


TASKS = {"wifi": _t_wifi, "bt": _t_bt, "air": _t_air, "dnd": _t_dnd, "vol": _t_vol,
         "mute": _t_mute, "bright": _t_bright, "player": _t_player}


def _load_state():
    try:
        with open(STATE_CACHE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(d):
    try:
        os.makedirs(os.path.dirname(STATE_CACHE), exist_ok=True)
        tmp = STATE_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, STATE_CACHE)
    except Exception:
        pass


class ControlCenter(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.inflight = set()
        self.state = _load_state()
        self.dragging = False
        self.updating = False
        self.vol_timer = None
        self.b_dragging = False
        self.b_updating = False
        self.b_timer = None
        self.art_path = None
        self.art_provider = None

        self._prepare_window(self)
        anchors, margins = _panel_placement(_bar_position())
        self.closing, self.shown, self.token, self.after_close = False, 0.0, 0, None
        self.edge = "BOTTOM" if "BOTTOM" in anchors else "TOP"
        self.margin = margins.get(self.edge, 0)
        self._layer(self, "controlcenter", anchors, margins, exclusive_kb=True)
        self.connect("key-press-event", self._on_key)

        box = SqBox(24, PAL["panel"], PAL["panel-border"], border_w=1.0, n=2.0,
                    orientation=Gtk.Orientation.VERTICAL, spacing=10)
        add_class(box, "panelbox")
        box.set_size_request(PANEL_WIDTH, -1)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(0)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        inner.set_margin_top(12)
        inner.set_margin_bottom(12)
        inner.set_margin_start(12)
        inner.set_margin_end(12)
        box.pack_start(inner, True, True, 0)
        self.add(box)

        inner.pack_start(self._build_top(), False, False, 0)
        if shutil.which("brightnessctl"):
            inner.pack_start(self._build_display(), False, False, 0)
        inner.pack_start(self._build_sound(), False, False, 0)
        inner.pack_start(self._build_player(), False, False, 0)

        self.backdrop = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self._prepare_window(self.backdrop)
        add_class(self.backdrop, "backdrop-win")
        self._layer(self.backdrop, "controlcenter-backdrop", ("TOP", "BOTTOM", "LEFT", "RIGHT"), {},
                    exclusive_kb=False)
        self.backdrop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.backdrop.connect("button-press-event", lambda *_: self.quit())

        if self.state:
            self._apply(self.state)
        self.refresh()
        GLib.timeout_add(REFRESH_MS, self.refresh)

    @staticmethod
    def _prepare_window(win):
        win.set_app_paintable(True)
        vis = win.get_screen().get_rgba_visual()
        if vis:
            win.set_visual(vis)
        win.set_decorated(False)

    @staticmethod
    def _layer(win, namespace, anchors, margins, exclusive_kb):
        if LS is None:
            return
        LS.init_for_window(win)
        LS.set_namespace(win, namespace)
        LS.set_layer(win, LS.Layer.OVERLAY)
        for a in anchors:
            LS.set_anchor(win, getattr(LS.Edge, a), True)
        for e, m in margins.items():
            LS.set_margin(win, getattr(LS.Edge, e), m)
        try:
            LS.set_keyboard_mode(win, LS.KeyboardMode.EXCLUSIVE if exclusive_kb else LS.KeyboardMode.NONE)
        except AttributeError:
            LS.set_keyboard_interactivity(win, exclusive_kb)

    def present_all(self):
        self.backdrop.show_all()
        GLib.idle_add(self._open)

    def _open(self):
        if not self.closing:
            self._frame(0.0)
            self.show_all()
            self._animate(1.0, 260)
        return False

    def _frame(self, value):
        self.shown = value
        self.get_child().set_opacity(value)
        if LS is not None:
            LS.set_margin(self, getattr(LS.Edge, self.edge), self.margin - round(14 * (1 - value)))

    def _animate(self, end, duration, done=None):
        self.token += 1
        token, begin, start = self.token, self.shown, GLib.get_monotonic_time()

        def step(*_):
            if token != self.token:
                return False
            t = min(1.0, (GLib.get_monotonic_time() - start) / (duration * 1000))
            ease = 1 - (1 - t) ** 3 if end else t * t * (3 - 2 * t)
            self._frame(begin + (end - begin) * ease)
            if t < 1:
                return True
            if done:
                done()
            return False

        self.add_tick_callback(step)

    def _finish(self):
        if self.after_close:
            cmd, self.after_close = self.after_close, None
            spawn(cmd)
        Gtk.main_quit()
        return False

    def quit(self, *_):
        if not self.closing:
            self.closing = True
            _save_state(self.state)
            self._animate(0.0, 200, self._finish)
            GLib.timeout_add(500, self._finish)
        return True

    def _on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.quit()
        return False

    def _build_top(self):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        left = SqBox(17, PAL["card"], orientation=Gtk.Orientation.VERTICAL, spacing=0)
        add_class(left, "card")
        left.set_size_request(LEFT_W, 110)
        left.set_homogeneous(True)
        left.set_margin_top(0)
        self.rows = {}
        specs = [
            ("wifi", "Wi-Fi", "\uf1eb", self._toggle_wifi, WIFI_POPUP),
            ("bt", "Bluetooth", "\uf293", self._toggle_bt, BT_POPUP),
            ("air", "Airplane Mode", "\uf072", self._toggle_air, None),
        ]
        for key, title, glyph, toggle, popup in specs:
            left.pack_start(self._make_row(key, title, glyph, toggle, popup), True, True, 0)
        row.pack_start(left, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_size_request(PANEL_WIDTH - 24 - LEFT_W - 8, 110)

        dnd = SqButton(17)
        add_class(dnd, "card")
        dnd.set_size_request(-1, 50)
        h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=7)
        h.set_margin_start(9)
        h.set_margin_end(6)
        self.dnd_circle = Gtk.Box()
        add_class(self.dnd_circle, "circle")
        self.dnd_circle.set_size_request(28, 28)
        self.dnd_circle.set_halign(Gtk.Align.CENTER)
        self.dnd_circle.set_valign(Gtk.Align.CENTER)
        self.dnd_circle.pack_start(Glyph("\uf186", "glyph", fit=14), True, True, 0)
        h.pack_start(self.dnd_circle, False, False, 0)
        h.pack_start(label("Focus", "tile-title"), True, True, 0)
        dnd.add(h)
        dnd.connect("clicked", lambda *_: self._toggle_dnd())
        right.pack_start(dnd, False, False, 0)

        small = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, homogeneous=True)
        for glyph, text, cmd in (TILE_A, TILE_B):
            small.pack_start(self._small_tile(glyph, text, cmd), True, True, 0)
        right.pack_start(small, True, True, 0)

        row.pack_start(right, True, True, 0)
        return row

    def _make_row(self, key, title, glyph, toggle, popup):
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=9)
        box.set_margin_start(9)
        box.set_margin_end(4)

        circle = icon_button(glyph)
        circle.connect("clicked", lambda *_: toggle())
        box.pack_start(circle, False, False, 0)

        txt = Gtk.Button()
        add_class(txt, "rowtext")
        txt.set_relief(Gtk.ReliefStyle.NONE)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        t = label(title, "rt-title")
        s = label("…", "rt-sub")
        v.pack_start(t, False, False, 0)
        if SHOW_SUBTITLES:
            v.pack_start(s, False, False, 0)
        v.set_valign(Gtk.Align.CENTER)
        txt.add(v)
        txt.set_halign(Gtk.Align.START)
        if popup:
            txt.connect("clicked", lambda *_: self._launch(popup))
        else:
            txt.connect("clicked", lambda *_: toggle())
        box.pack_start(txt, True, True, 0)

        self.rows[key] = (circle, s)
        return box

    def _small_tile(self, glyph, text, cmd):
        b = SqButton(17)
        add_class(b, "card")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        v.set_valign(Gtk.Align.CENTER)
        ic = Glyph(glyph, "small-icon", fit=17)
        ic.set_size_request(-1, 22)
        v.pack_start(ic, False, False, 0)
        v.pack_start(label(text, "small-title", xalign=0.5), False, False, 0)
        b.add(v)
        b.connect("clicked", lambda *_: self._launch(cmd))
        return b

    def _slider_overlay(self, glyph, lo=0):
        overlay = Gtk.Overlay()
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, 100, 1)
        scale.set_draw_value(False)
        scale.set_hexpand(True)
        scale.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        overlay.add(scale)
        icon = Glyph(glyph, "vol-icon")
        icon.set_size_request(22, 22)
        icon.set_halign(Gtk.Align.START)
        icon.set_valign(Gtk.Align.CENTER)
        overlay.add_overlay(icon)
        overlay.set_overlay_pass_through(icon, True)
        return overlay, scale, icon

    def _build_display(self):
        card = SqBox(17, PAL["card"], orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_class(card, "card")
        card.set_margin_top(0)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        inner.set_margin_top(9)
        inner.set_margin_bottom(11)
        inner.set_margin_start(12)
        inner.set_margin_end(12)
        inner.pack_start(label("Display", "sect"), False, False, 0)

        overlay, self.b_scale, self.b_icon = self._slider_overlay("\uf185", lo=1)
        self.b_scale.connect("button-press-event", self._b_drag_start)
        self.b_scale.connect("button-release-event", self._b_drag_end)
        self.b_scale.connect("value-changed", self._on_brightness)
        inner.pack_start(overlay, False, False, 0)

        card.pack_start(inner, False, False, 0)
        return card

    def _b_drag_start(self, *_):
        self.b_dragging = True
        return False

    def _b_drag_end(self, *_):
        self.b_dragging = False
        return False

    def _on_brightness(self, scale):
        if self.b_updating:
            return
        if self.b_timer:
            GLib.source_remove(self.b_timer)
        val = max(1, int(scale.get_value()))
        self.b_timer = GLib.timeout_add(60, self._apply_brightness, val)

    def _apply_brightness(self, val):
        self.b_timer = None
        spawn(f"brightnessctl -q set {val}%")
        return False

    def _build_sound(self):
        card = SqBox(17, PAL["card"], orientation=Gtk.Orientation.VERTICAL, spacing=8)
        add_class(card, "card")
        card.set_margin_top(0)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        inner.set_margin_top(9)
        inner.set_margin_bottom(11)
        inner.set_margin_start(12)
        inner.set_margin_end(12)
        inner.pack_start(label("Sound", "sect"), False, False, 0)

        line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        overlay, self.scale, self.vol_icon = self._slider_overlay("\uf027")
        self.scale.connect("button-press-event", self._drag_start)
        self.scale.connect("button-release-event", self._drag_end)
        self.scale.connect("value-changed", self._on_volume)
        line.pack_start(overlay, True, True, 0)

        out = icon_button("\uf025")
        out.connect("clicked", lambda *_: self._launch(SOUND_POPUP))
        line.pack_start(out, False, False, 0)

        inner.pack_start(line, False, False, 0)
        card.pack_start(inner, False, False, 0)
        return card

    def _drag_start(self, *_):
        self.dragging = True
        return False

    def _drag_end(self, *_):
        self.dragging = False
        return False

    def _on_volume(self, scale):
        if self.updating:
            return
        if self.vol_timer:
            GLib.source_remove(self.vol_timer)
        val = int(scale.get_value())
        self.vol_timer = GLib.timeout_add(60, self._apply_volume, val)

    def _apply_volume(self, val):
        self.vol_timer = None
        spawn(f"pactl set-sink-volume @DEFAULT_SINK@ {val}%")
        return False

    def _build_player(self):
        card = SqBox(17, PAL["card"], orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        add_class(card, "card")
        card.set_size_request(-1, 62)
        card.set_margin_top(0)

        self.art = Gtk.Box()
        add_class(self.art, "art")
        self.art.set_valign(Gtk.Align.CENTER)
        self.art.set_margin_start(11)
        self.art_icon = label("\uf001", "art-icon", xalign=0.5)
        self.art_icon.set_halign(Gtk.Align.CENTER)
        self.art_icon.set_valign(Gtk.Align.CENTER)
        self.art_icon.set_no_show_all(True)
        self.art_icon.show()
        self.art.pack_start(self.art_icon, True, True, 0)
        card.pack_start(self.art, False, False, 0)

        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        v.set_valign(Gtk.Align.CENTER)
        self.np_title = label("Music", "np-title")
        self.np_title.set_ellipsize(Pango.EllipsizeMode.END)
        self.np_title.set_max_width_chars(26)
        self.np_artist = label("", "np-artist")
        self.np_artist.set_ellipsize(Pango.EllipsizeMode.END)
        self.np_artist.set_max_width_chars(28)
        v.pack_start(self.np_title, False, False, 0)
        v.pack_start(self.np_artist, False, False, 0)
        card.pack_start(v, True, True, 0)

        self.play_btn = Gtk.Button(label="\uf04b")
        add_class(self.play_btn, "mini")
        self.play_btn.set_valign(Gtk.Align.CENTER)
        self.play_btn.connect("clicked", lambda *_: self._act("playerctl play-pause"))
        nxt = Gtk.Button(label="\uf051")
        add_class(nxt, "mini")
        nxt.set_valign(Gtk.Align.CENTER)
        nxt.set_margin_end(10)
        nxt.connect("clicked", lambda *_: self._act("playerctl next"))
        card.pack_start(self.play_btn, False, False, 0)
        card.pack_start(nxt, False, False, 0)
        return card

    def _set_art(self, path):
        if path == self.art_path:
            return
        self.art_path = path
        ctx = self.art.get_style_context()
        if self.art_provider:
            ctx.remove_provider(self.art_provider)
            self.art_provider = None
        if path:
            p = Gtk.CssProvider()
            uri = GLib.filename_to_uri(path, None)
            try:
                p.load_from_data(f'.art {{ background-image: url("{uri}"); }}'.encode())
            except GLib.Error:
                return
            ctx.add_provider(p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            self.art_provider = p
            self.art_icon.hide()
        else:
            self.art_icon.show()

    def _fetch_art(self, url):
        try:
            os.makedirs(ART_DIR, exist_ok=True)
            dest = os.path.join(ART_DIR, hashlib.md5(url.encode()).hexdigest())
            if not os.path.exists(dest):
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=4) as r, open(dest, "wb") as f:
                    f.write(r.read())
            GLib.idle_add(self._set_art, dest)
        except Exception:
            GLib.idle_add(self._set_art, None)

    def _act(self, cmd):
        def run():
            try:
                subprocess.run(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=5, start_new_session=True)
            except Exception:
                pass
            GLib.idle_add(self._after_act)
        threading.Thread(target=run, daemon=True).start()

    def _after_act(self):
        self.refresh()
        GLib.timeout_add(300, lambda: (self.refresh(), False)[1])
        return False

    def _launch(self, cmd):
        if not self.closing:
            self.after_close = os.path.expandvars(os.path.expanduser(cmd))
            self.quit()

    def _flip(self, key, new_on, sub):
        circle, lab = self.rows[key]
        set_on(circle, new_on)
        if sub is not None:
            lab.set_text(sub)

    def _toggle_wifi(self):
        on = self.rows["wifi"][0].get_style_context().has_class("on")
        self._flip("wifi", not on, "Off" if on else "…")
        self._act("nmcli radio wifi off" if on else "nmcli radio wifi on")

    def _toggle_bt(self):
        on = self.rows["bt"][0].get_style_context().has_class("on")
        self._flip("bt", not on, "Off" if on else "On")
        self._act("bluetoothctl power off" if on else "rfkill unblock bluetooth; bluetoothctl power on")

    def _toggle_air(self):
        on = self.rows["air"][0].get_style_context().has_class("on")
        self._flip("air", not on, "Off" if on else "On")
        self._act("rfkill unblock all" if on else "rfkill block all")

    def _toggle_dnd(self):
        on = self.dnd_circle.get_style_context().has_class("on")
        set_on(self.dnd_circle, not on)
        self._act("swaync-client -d -sw")

    def refresh(self):
        for name, fn in TASKS.items():
            if name == "bright" and not hasattr(self, "b_scale"):
                continue
            if name in self.inflight:
                continue
            self.inflight.add(name)
            threading.Thread(target=self._run_task, args=(name, fn), daemon=True).start()
        return True

    def _run_task(self, name, fn):
        try:
            data = fn()
        except Exception:
            data = {}
        GLib.idle_add(self._task_done, name, data)

    def _task_done(self, name, data):
        self.inflight.discard(name)
        if data:
            self.state.update(data)
            self._apply(data)
        return False

    def _apply(self, s):
        for key in ("wifi", "bt", "air"):
            circle, sub = self.rows[key]
            if f"{key}_on" in s:
                set_on(circle, bool(s[f"{key}_on"]))
            if f"{key}_sub" in s:
                sub.set_text(s[f"{key}_sub"])
        if "dnd" in s:
            set_on(self.dnd_circle, bool(s["dnd"]))

        if s.get("vol") is not None and not self.dragging:
            self.updating = True
            self.scale.set_value(min(s["vol"], 100))
            self.updating = False
        if "muted" in s:
            self.vol_icon.set_text("\uf6a9" if s["muted"] else "\uf027")

        if hasattr(self, "b_scale") and s.get("bright") is not None and not self.b_dragging:
            self.b_updating = True
            self.b_scale.set_value(max(1, min(s["bright"], 100)))
            self.b_updating = False

        if "meta" in s:
            meta = s["meta"]
            if meta and len(meta) >= 4 and (meta[1] or meta[2]):
                status, title, artist, art = meta[0], meta[1], meta[2], meta[3]
                self.np_title.set_text(title or "Unknown")
                self.np_artist.set_text(artist)
                self.play_btn.set_label("\uf04c" if status == "Playing" else "\uf04b")
                if art.startswith("file://"):
                    self._set_art(art[7:])
                elif art.startswith("http"):
                    dest = os.path.join(ART_DIR, hashlib.md5(art.encode()).hexdigest())
                    if os.path.exists(dest):
                        self._set_art(dest)
                    else:
                        threading.Thread(target=self._fetch_art, args=(art,), daemon=True).start()
                else:
                    self._set_art(None)
            else:
                self.np_title.set_text("Music")
                self.np_artist.set_text("")
                self.play_btn.set_label("\uf04b")
                self._set_art(None)
        return False


def enable_blur():
    if not BLUR_SWAYFX or not shutil.which("swaymsg"):
        return
    fx = "blur enable; blur_ignore_transparent enable; corner_radius 24"
    sh(f"swaymsg 'layer_effects \"controlcenter\" \"{fx}\"'", timeout=1.0)


def main():
    if LS is None:
        sys.stderr.write("Нет typelib GtkLayerShell 0.1: установи gtk-layer-shell "
                         "(Arch: gtk-layer-shell, Debian/Ubuntu: gir1.2-gtklayershell-0.1)\n")
        sys.exit(1)
    single_instance()
    enable_blur()
    provider = Gtk.CssProvider()
    provider.connect("parsing-error",
                     lambda _p, sec, err: sys.stderr.write(f"CSS: {sec.get_start_line()}: {err.message}\n"))
    try:
        provider.load_from_data(build_css())
    except GLib.Error as e:
        sys.stderr.write(f"CSS error: {e.message}\n")
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    win = ControlCenter()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, win.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, win.quit)
    win.present_all()
    Gtk.main()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
