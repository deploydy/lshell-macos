#!/usr/bin/env python3
import atexit
import getpass
import glob
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import traceback

NAME = os.path.splitext(os.path.basename(__file__))[0]
NAMESPACE = "applemenu"
CACHE = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
LOG = os.path.join(CACHE, "macos-applemenu.log")
PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "macos-applemenu.pid")

THEME = "dark"
MENU_WIDTH = 250
MARGIN_BAR = 4
MARGIN_SIDE = 8
ALWAYS_TOP = False
BLUR_SWAYFX = True
CONFIRM_TIMEOUT_MS = 3000
ABOUT_TERMINAL = "kitty --class=python_popup"
ABOUT_APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "aboutpc.py")


def _focused_pid(node):
    if node.get("focused") and node.get("pid"):
        return node["pid"]
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        pid = _focused_pid(child)
        if pid:
            return pid
    return None


def force_quit_focused():
    try:
        r = subprocess.run(["swaymsg", "-t", "get_tree"], capture_output=True, text=True, timeout=2.0)
        pid = _focused_pid(json.loads(r.stdout))
        if pid:
            os.kill(pid, signal.SIGKILL)
    except Exception:
        pass


def _find_window(node, rx):
    props = node.get("window_properties") or {}
    names = (node.get("app_id"), props.get("class"), node.get("name") if node.get("pid") else None)
    if node.get("pid") and any(n and rx.search(n) for n in names):
        return node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        found = _find_window(child, rx)
        if found:
            return found
    return None


def center_window(pattern, timeout=10.0):
    import time
    rx = re.compile(pattern, re.I)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = subprocess.run(["swaymsg", "-t", "get_tree"], capture_output=True, text=True, timeout=2.0)
            win = _find_window(json.loads(r.stdout), rx)
            if win:
                subprocess.run(["swaymsg", f"[con_id={win['id']}] floating enable, move position center"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2.0)
                return
        except Exception:
            pass
        time.sleep(0.15)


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


if "--force-quit" in sys.argv:
    force_quit_focused()
    sys.exit(0)

if "--center" in sys.argv:
    i = sys.argv.index("--center")
    center_window(sys.argv[i + 1] if i + 1 < len(sys.argv) else "")
    sys.exit(0)

os.environ.setdefault("GDK_BACKEND", "wayland")
_setup_log()
_preload_layer_shell()

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell as LS
except (ValueError, ImportError):
    LS = None

PALETTES = {
    "dark": {
        "fg": "#ffffff",
        "fg-dim": "rgba(255, 255, 255, 0.35)",
        "panel": "rgba(30, 30, 34, 0.38)",
        "panel-border": "rgba(255, 255, 255, 0.42)",
        "accent": "#0a84ff",
        "danger": "#ff453a",
        "sep": "rgba(255, 255, 255, 0.18)",
    },
    "light": {
        "fg": "#1d1d1f",
        "fg-dim": "rgba(29, 29, 31, 0.35)",
        "panel": "rgba(236, 240, 248, 0.45)",
        "panel-border": "rgba(255, 255, 255, 0.90)",
        "accent": "#0a84ff",
        "danger": "#ff3b30",
        "sep": "rgba(60, 60, 67, 0.18)",
    },
}

CSS_BODY = """
* {
  font-family: "SF Pro Text", "SF Pro Display", "Inter", "Noto Sans", sans-serif;
  font-weight: 500;
  text-shadow: none;
  -gtk-icon-shadow: none;
}
window { background: transparent; }
window.backdrop-win { background-color: rgba(0, 0, 0, 0.001); }
.panelbox { background: none; border: none; }

button.mi, button.mi:hover, button.mi:active, button.mi:focus {
  background-image: none;
  background-color: transparent;
  border: none;
  box-shadow: none;
  outline-style: none;
  padding: 0;
  margin: 0;
  min-height: 24px;
  min-width: 0;
  border-radius: 7px;
}
button.mi label { font-size: 13px; color: @fg; padding: 0 10px; }
button.mi:disabled label { color: @fg-dim; }
button.mi.sel, button.mi.sel:hover, button.mi.sel:active { background-color: @accent; }
button.mi.sel label { color: #ffffff; }
button.mi.danger, button.mi.danger:hover, button.mi.danger:active,
button.mi.danger.sel { background-color: @danger; }
button.mi.danger label { color: #ffffff; }

separator.msep {
  min-height: 1px;
  border: none;
  background-color: @sep;
  margin: 4px 10px;
}
"""

PAL = PALETTES.get(THEME, PALETTES["dark"])
SQ_N = 4.2


def build_css():
    head = "".join(f"@define-color {k} {v};\n" for k, v in PAL.items())
    return (head + CSS_BODY).encode()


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


def sh(cmd, timeout=2.0):
    try:
        env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, env=env)
        return r.stdout.strip()
    except Exception:
        return ""


def _child_env():
    env = dict(os.environ)
    env.pop("CC_REEXEC", None)
    keep = [p for p in re.split(r"[ :]+", env.get("LD_PRELOAD", "")) if p and "gtk-layer-shell" not in p]
    if keep:
        env["LD_PRELOAD"] = " ".join(keep)
    else:
        env.pop("LD_PRELOAD", None)
    return env


def spawn(cmd):
    subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True, env=_child_env())


def single_instance():
    try:
        pid = int(open(PIDFILE).read().strip())
        cmdline = open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="ignore")
        if NAME in cmdline and pid != os.getpid():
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


def _bar_position():
    forced = os.environ.get("AM_BAR_POSITION", "").strip().lower()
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


def _placement(pos):
    if ALWAYS_TOP:
        pos = "top"
    if pos == "bottom":
        return ("BOTTOM", "LEFT"), {"BOTTOM": MARGIN_BAR, "LEFT": MARGIN_SIDE}
    if pos == "left":
        return ("TOP", "LEFT"), {"TOP": MARGIN_SIDE, "LEFT": MARGIN_BAR}
    if pos == "right":
        return ("TOP", "LEFT"), {"TOP": MARGIN_SIDE, "LEFT": MARGIN_SIDE}
    return ("TOP", "LEFT"), {"TOP": MARGIN_BAR, "LEFT": MARGIN_SIDE}


def first_cmd(*candidates):
    for c in candidates:
        if shutil.which(c.split()[0]):
            return c
    return None


def about_cmd():
    if os.path.isfile(ABOUT_APP):
        return f"{shlex.quote(sys.executable)} {shlex.quote(ABOUT_APP)}"
    tool = first_cmd("fastfetch", "neofetch", "screenfetch")
    if not tool or not shutil.which(ABOUT_TERMINAL.split()[0]):
        return None
    return f'{ABOUT_TERMINAL} bash -c \'{tool}; echo; read -n1 -s -r\''


def force_quit_cmd():
    if not shutil.which("swaymsg"):
        return None
    return f"sleep 0.2; {shlex.quote(sys.executable)} {shlex.quote(os.path.abspath(__file__))} --force-quit"


def app_store_cmd():
    if not shutil.which("pachub"):
        return None
    if not shutil.which("swaymsg"):
        return "pachub"
    me = f"{shlex.quote(sys.executable)} {shlex.quote(os.path.abspath(__file__))}"
    return f"{me} --center pachub & pachub"


def menu_items():
    user = getpass.getuser()
    logout = "swaymsg exit" if shutil.which("swaymsg") else f"loginctl terminate-user {user}"
    return [
        ("About This PC", about_cmd(), None),
        None,
        ("System Settings…", first_cmd("python3 ~/.config/lshell.py"), None),
        ("App Store…", app_store_cmd(), None),
        None,
        ("Force Quit", force_quit_cmd(), None),
        None,
        ("Sleep", "systemctl suspend", None),
        ("Restart…", "systemctl reboot", "Confirm Restart"),
        ("Shut Down…", "systemctl poweroff", "Confirm Shut Down"),
        None,
        ("Lock Screen", first_cmd("swaylock", "gtklock", "hyprlock", "loginctl lock-session"), None),
        (f"Log Out {user}…", logout, "Confirm Log Out"),
    ]


class AppleMenu(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.entries = []
        self.sel = None

        self._prepare_window(self)
        anchors, margins = _placement(_bar_position())
        self.closing, self.shown, self.token, self.after_close = False, 0.0, 0, None
        self.edge = "BOTTOM" if "BOTTOM" in anchors else "TOP"
        self.margin = margins.get(self.edge, 0)
        self._layer(self, NAMESPACE, anchors, margins, exclusive_kb=True)
        self.connect("key-press-event", self._on_key)

        box = SqBox(14, PAL["panel"], PAL["panel-border"], border_w=1.0, n=2.0,
                    orientation=Gtk.Orientation.VERTICAL, spacing=0)
        add_class(box, "panelbox")
        box.set_size_request(MENU_WIDTH, -1)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        inner.set_margin_top(6)
        inner.set_margin_bottom(6)
        inner.set_margin_start(6)
        inner.set_margin_end(6)
        box.pack_start(inner, True, True, 0)
        self.add(box)

        for spec in menu_items():
            if spec is None:
                sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
                add_class(sep, "msep")
                inner.pack_start(sep, False, False, 0)
            else:
                inner.pack_start(self._make_row(spec), False, False, 0)

        self.backdrop = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self._prepare_window(self.backdrop)
        add_class(self.backdrop, "backdrop-win")
        self._layer(self.backdrop, NAMESPACE + "-backdrop", ("TOP", "BOTTOM", "LEFT", "RIGHT"), {},
                    exclusive_kb=False)
        self.backdrop.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.backdrop.connect("button-press-event", lambda *_: self.quit())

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
            self._animate(0.0, 200, self._finish)
            GLib.timeout_add(500, self._finish)
        return True

    def _make_row(self, spec):
        title, cmd, confirm = spec
        lab = Gtk.Label(label=title)
        lab.set_xalign(0.0)
        btn = Gtk.Button()
        btn.add(lab)
        btn.set_relief(Gtk.ReliefStyle.NONE)
        btn.set_can_focus(False)
        add_class(btn, "mi")
        entry = {"btn": btn, "label": lab, "title": title, "cmd": cmd, "confirm": confirm,
                 "armed": False, "timer": None}
        idx = len(self.entries)
        self.entries.append(entry)
        if cmd:
            btn.connect("clicked", lambda *_: self._activate(entry))
            btn.connect("enter-notify-event", lambda *_: self._set_sel(idx) or False)
            btn.connect("leave-notify-event", self._on_leave, idx)
        else:
            btn.set_sensitive(False)
        return btn

    def _on_leave(self, _w, ev, idx):
        if ev.detail != Gdk.NotifyType.INFERIOR and self.sel == idx:
            self._set_sel(None)
        return False

    def _set_sel(self, idx):
        if self.sel == idx:
            return
        if self.sel is not None:
            self.entries[self.sel]["btn"].get_style_context().remove_class("sel")
        self.sel = idx
        if idx is not None:
            self.entries[idx]["btn"].get_style_context().add_class("sel")

    def _move(self, step):
        enabled = [i for i, e in enumerate(self.entries) if e["cmd"]]
        if not enabled:
            return
        if self.sel is None or self.sel not in enabled:
            self._set_sel(enabled[0] if step > 0 else enabled[-1])
            return
        pos = enabled.index(self.sel)
        self._set_sel(enabled[(pos + step) % len(enabled)])

    def _on_key(self, _w, ev):
        k = ev.keyval
        if k == Gdk.KEY_Escape:
            self.quit()
            return True
        if k in (Gdk.KEY_Down, Gdk.KEY_Up):
            self._move(1 if k == Gdk.KEY_Down else -1)
            return True
        if k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.sel is not None:
            self._activate(self.entries[self.sel])
            return True
        return False

    def _activate(self, entry):
        if entry["confirm"] and not entry["armed"]:
            for other in self.entries:
                if other is not entry and other["armed"]:
                    self._disarm(other)
            entry["armed"] = True
            entry["label"].set_text(entry["confirm"])
            entry["btn"].get_style_context().add_class("danger")
            entry["timer"] = GLib.timeout_add(CONFIRM_TIMEOUT_MS, self._on_timeout, entry)
            return
        if not self.closing:
            self.after_close = os.path.expandvars(os.path.expanduser(entry["cmd"]))
            self.quit()

    def _on_timeout(self, entry):
        entry["timer"] = None
        self._disarm(entry)
        return False

    def _disarm(self, entry):
        if entry["timer"]:
            GLib.source_remove(entry["timer"])
            entry["timer"] = None
        entry["armed"] = False
        entry["label"].set_text(entry["title"])
        entry["btn"].get_style_context().remove_class("danger")


def enable_blur():
    if not BLUR_SWAYFX or not shutil.which("swaymsg"):
        return
    fx = "blur enable; blur_ignore_transparent enable; corner_radius 14"
    sh(f"swaymsg 'layer_effects \"{NAMESPACE}\" \"{fx}\"'", timeout=1.0)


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
    win = AppleMenu()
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
