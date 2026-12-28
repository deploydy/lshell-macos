import atexit
import getpass
import glob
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
APP_ID = "aboutpc"
CACHE = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
LOG = os.path.join(CACHE, "macos-aboutpc.log")
PIDFILE = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "macos-aboutpc.pid")

WIDTH = 300
CORNER_RADIUS = 18
BLUR_SWAYFX = True
MORE_INFO_TERMINAL = "kitty --class=python_popup"
TITLE = None
SUBTITLE = None
ICON = None

JUNK = ("", "System Product Name", "To Be Filled By O.E.M.", "Default string", "Not Specified",
        "System Version", "Type1ProductConfigId", "0")

APPLE_MODELS = {
    "MacBookPro9,1": ("MacBook Pro", "15-inch, Mid 2012"),
    "MacBookPro9,2": ("MacBook Pro", "13-inch, Mid 2012"),
    "MacBookPro10,1": ("MacBook Pro", "Retina, 15-inch, Mid 2012"),
    "MacBookPro10,2": ("MacBook Pro", "Retina, 13-inch, Late 2012"),
    "MacBookPro11,1": ("MacBook Pro", "Retina, 13-inch, Late 2013"),
    "MacBookPro11,2": ("MacBook Pro", "Retina, 15-inch, Late 2013"),
    "MacBookPro11,3": ("MacBook Pro", "Retina, 15-inch, Late 2013"),
    "MacBookPro11,4": ("MacBook Pro", "Retina, 15-inch, Mid 2015"),
    "MacBookPro11,5": ("MacBook Pro", "Retina, 15-inch, Mid 2015"),
    "MacBookPro12,1": ("MacBook Pro", "Retina, 13-inch, Early 2015"),
}

LAPTOP_CHASSIS = (8, 9, 10, 14, 30, 31, 32)
DESKTOP_CHASSIS = (3, 4, 5, 6, 7, 13, 15, 16, 17, 23, 24, 35, 36)
VENDOR_SHORT = (
    ("micro-star", "MSI"),
    ("asustek", "ASUS"),
    ("gigabyte", "Gigabyte"),
    ("hewlett", "HP"),
    ("dell", "Dell"),
    ("lenovo", "Lenovo"),
    ("acer", "Acer"),
    ("apple", "Apple"),
)
BOARD_CODE = re.compile(r"^MS-[0-9A-Za-z]{4}$")
MEMORY_SIZES = (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 192, 256, 384, 512)
CORE_WORDS = {1: "Single", 2: "Dual", 4: "Quad", 6: "6", 8: "8", 10: "10", 12: "12", 16: "16"}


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


os.environ.setdefault("GDK_BACKEND", "wayland")
_setup_log()

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import GLib

GLib.set_prgname(APP_ID)

from gi.repository import Gdk, Gtk, Pango

Gdk.set_program_class(APP_ID)

THEMES = {
    "light": {"fg": "#1d1d1f", "fg-dim": "#6e6e73", "fg-val": "rgba(0, 0, 0, 0.75)", "panel": "rgba(248,248,252,0.72)",
              "panel-border": "rgba(255, 255, 255, 0.85)", "btn": "rgba(0, 0, 0, 0.08)", "btn-hover": "rgba(0, 0, 0, 0.13)", "btn-active": "rgba(0, 0, 0, 0.2)"},
    "dark": {"fg": "#f5f5f7", "fg-dim": "#a1a1a6", "fg-val": "rgba(255, 255, 255, 0.80)", "panel": "rgba(8,8,10,0.74)",
             "panel-border": "rgba(255, 255, 255, 0.30)", "btn": "rgba(255, 255, 255, 0.14)", "btn-hover": "rgba(255, 255, 255, 0.24)", "btn-active": "rgba(255, 255, 255, 0.34)"},
    "blue": {"fg": "#f0f5ff", "fg-dim": "#9db0d4", "fg-val": "rgba(255, 255, 255, 0.80)", "panel": "rgba(8,18,40,0.78)",
             "panel-border": "rgba(255, 255, 255, 0.30)", "btn": "rgba(255, 255, 255, 0.14)", "btn-hover": "rgba(255, 255, 255, 0.24)", "btn-active": "rgba(255, 255, 255, 0.34)"},
    "purple": {"fg": "#f7f1ff", "fg-dim": "#b9a6d6", "fg-val": "rgba(255, 255, 255, 0.80)", "panel": "rgba(24,12,40,0.78)",
               "panel-border": "rgba(255, 255, 255, 0.30)", "btn": "rgba(255, 255, 255, 0.14)", "btn-hover": "rgba(255, 255, 255, 0.24)", "btn-active": "rgba(255, 255, 255, 0.34)"},
    "green": {"fg": "#effcf5", "fg-dim": "#9cc4b0", "fg-val": "rgba(255, 255, 255, 0.80)", "panel": "rgba(8,28,20,0.78)",
              "panel-border": "rgba(255, 255, 255, 0.30)", "btn": "rgba(255, 255, 255, 0.14)", "btn-hover": "rgba(255, 255, 255, 0.24)", "btn-active": "rgba(255, 255, 255, 0.34)"},
    "red": {"fg": "#fff1f2", "fg-dim": "#d6a6ad", "fg-val": "rgba(255, 255, 255, 0.80)", "panel": "rgba(36,10,14,0.78)",
            "panel-border": "rgba(255, 255, 255, 0.30)", "btn": "rgba(255, 255, 255, 0.14)", "btn-hover": "rgba(255, 255, 255, 0.24)", "btn-active": "rgba(255, 255, 255, 0.34)"},
}


def palette():
    for name in ("aboutpc_theme", "theme"):
        try:
            with open(os.path.join(GLib.get_user_config_dir(), "lshell", name)) as f:
                return THEMES[f.read().strip()]
        except (OSError, KeyError):
            pass
    return THEMES["dark"]


PAL = palette()

CSS_BODY = """
* {
  font-family: "SF Pro Text", "SF Pro Display", "Inter", "Noto Sans",
               "Font Awesome 6 Free", "Symbols Nerd Font", sans-serif;
  font-weight: 600;
  text-shadow: none;
}
window { background: transparent; }
.panelbox { background: none; border: none; }
.title { font-size: 21px; font-weight: 700; color: @fg; }
.subtitle { font-size: 11px; font-weight: 500; color: @fg-dim; }
.key { font-size: 11px; font-weight: 700; color: @fg; }
.val { font-size: 11px; font-weight: 500; color: @fg-val; }
.foot { font-size: 10px; font-weight: 500; color: @fg-dim; }
button.more {
  background-image: none;
  background-color: @btn;
  border: none;
  box-shadow: none;
  border-radius: 7px;
  padding: 3px 16px;
  min-height: 0;
  min-width: 0;
  color: @fg;
  transition: background-color 150ms ease;
}
button.more label { font-size: 12px; font-weight: 600; color: @fg; }
button.more:hover { background-color: @btn-hover; }
button.more:active { background-color: @btn-active; }
"""


def build_css():
    head = "".join(f"@define-color {k} {v};\n" for k, v in PAL.items())
    return (head + CSS_BODY).encode()


def _rgba(css):
    c = Gdk.RGBA()
    c.parse(css)
    return c


def _src(cr, c):
    cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)


def squircle_path(cr, x0, y0, x1, y1, r, n=2.0):
    r = max(0.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    e = 2.0 / n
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
    def __init__(self, radius, fill, border=None, border_w=1.0, n=2.0, **kw):
        super().__init__(**kw)
        self._r = radius
        self._bw = border_w
        self._n = n
        self._fill = _rgba(fill)
        self._border = _rgba(border) if border else None

    def do_draw(self, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        cr.new_path()
        squircle_path(cr, 0, 0, w, h, self._r, self._n)
        _src(cr, self._fill)
        cr.fill()
        if self._border is not None:
            o = self._bw / 2
            squircle_path(cr, o, o, w - o, h - o, self._r - o, self._n)
            _src(cr, self._border)
            cr.set_line_width(self._bw)
            cr.stroke()
        else:
            cr.new_path()
        return Gtk.Box.do_draw(self, cr)


def rrect(cr, x, y, w, h, tl, tr, br, bl):
    cr.new_sub_path()
    cr.arc(x + w - tr, y + tr, tr, -math.pi / 2, 0)
    cr.arc(x + w - br, y + h - br, br, 0, math.pi / 2)
    cr.arc(x + bl, y + h - bl, bl, math.pi / 2, math.pi)
    cr.arc(x + tl, y + tl, tl, math.pi, 3 * math.pi / 2)
    cr.close_path()


def vgrad(x0, y0, x1, y1, stops):
    g = cairo.LinearGradient(x0, y0, x1, y1)
    for off, r, gr, b, a in stops:
        g.add_color_stop_rgba(off, r, gr, b, a)
    return g


def draw_pc(cr, w, h):
    cx = w / 2.0
    left = cx - 82

    cr.save()
    cr.translate(cx, 141)
    cr.scale(1, 0.15)
    sh = cairo.RadialGradient(0, 0, 0, 0, 0, 80)
    sh.add_color_stop_rgba(0, 0, 0, 0, 0.5)
    sh.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.set_source(sh)
    cr.arc(0, 0, 80, 0, 2 * math.pi)
    cr.fill()
    cr.restore()

    silver = [(0, 0.93, 0.93, 0.94, 1), (1, 0.70, 0.70, 0.72, 1)]
    cr.move_to(cx - 14, 117)
    cr.line_to(cx + 14, 117)
    cr.line_to(cx + 19, 135)
    cr.line_to(cx - 19, 135)
    cr.close_path()
    cr.set_source(vgrad(0, 117, 0, 135, [(0, 0.80, 0.80, 0.82, 1), (1, 0.62, 0.62, 0.64, 1)]))
    cr.fill()
    rrect(cr, cx - 40, 132, 80, 7, 3, 3, 3, 3)
    cr.set_source(vgrad(0, 132, 0, 139, silver))
    cr.fill()

    rrect(cr, left, 98, 164, 20, 0, 0, 5, 5)
    cr.set_source(vgrad(0, 98, 0, 118, silver))
    cr.fill()

    rrect(cr, left, 8, 164, 90, 6, 6, 0, 0)
    cr.set_source(vgrad(0, 8, 0, 98, [(0, 0.13, 0.13, 0.14, 1), (1, 0.04, 0.04, 0.05, 1)]))
    cr.fill()

    sx, sy, sw, sh_ = left + 7, 15, 150, 76
    rrect(cr, sx, sy, sw, sh_, 2, 2, 2, 2)
    cr.set_source(vgrad(0, sy, 0, sy + sh_, [(0, 0.38, 0.69, 0.95, 1), (1, 0.26, 0.54, 0.86, 1)]))
    cr.fill_preserve()
    cr.save()
    cr.clip()
    cr.move_to(sx, sy)
    cr.line_to(sx + 100, sy)
    cr.line_to(sx + 38, sy + sh_)
    cr.line_to(sx, sy + sh_)
    cr.close_path()
    cr.set_source(vgrad(sx, sy, sx + 100, sy + sh_, [(0, 1, 1, 1, 0.22), (1, 1, 1, 1, 0.0)]))
    cr.fill()
    cr.restore()

    cr.arc(cx, 11.5, 1.2, 0, 2 * math.pi)
    cr.set_source_rgba(0.35, 0.35, 0.38, 1)
    cr.fill()


def draw_laptop(cr, w, h):
    cx = w / 2.0
    cr.save()
    cr.translate(cx, 127)
    cr.scale(1, 0.13)
    sh = cairo.RadialGradient(0, 0, 0, 0, 0, 98)
    sh.add_color_stop_rgba(0, 0, 0, 0, 0.5)
    sh.add_color_stop_rgba(1, 0, 0, 0, 0)
    cr.set_source(sh)
    cr.arc(0, 0, 98, 0, 2 * math.pi)
    cr.fill()
    cr.restore()

    silver = [(0, 0.94, 0.94, 0.95, 1), (1, 0.72, 0.72, 0.74, 1)]
    lid_w, lid_h = 128, 82
    lx, ly = cx - lid_w / 2.0, 34

    rrect(cr, lx, ly, lid_w, lid_h, 7, 7, 0, 0)
    cr.set_source(vgrad(0, ly, 0, ly + lid_h, [(0, 0.13, 0.13, 0.14, 1), (1, 0.05, 0.05, 0.06, 1)]))
    cr.fill()

    sx, sy, sw, sh_ = lx + 6, ly + 7, lid_w - 12, lid_h - 13
    rrect(cr, sx, sy, sw, sh_, 2, 2, 2, 2)
    cr.set_source(vgrad(0, sy, 0, sy + sh_, [(0, 0.38, 0.69, 0.95, 1), (1, 0.26, 0.54, 0.86, 1)]))
    cr.fill_preserve()
    cr.save()
    cr.clip()
    cr.move_to(sx, sy)
    cr.line_to(sx + 84, sy)
    cr.line_to(sx + 32, sy + sh_)
    cr.line_to(sx, sy + sh_)
    cr.close_path()
    cr.set_source(vgrad(sx, sy, sx + 84, sy + sh_, [(0, 1, 1, 1, 0.22), (1, 1, 1, 1, 0.0)]))
    cr.fill()
    cr.restore()

    cr.arc(cx, ly + 3.5, 1.1, 0, 2 * math.pi)
    cr.set_source_rgba(0.35, 0.35, 0.38, 1)
    cr.fill()

    by = ly + lid_h
    rrect(cr, cx - 84, by, 168, 8, 1, 1, 5, 5)
    cr.set_source(vgrad(0, by, 0, by + 8, silver))
    cr.fill()
    rrect(cr, cx - 17, by, 34, 3, 0, 0, 3, 3)
    cr.set_source_rgba(0.55, 0.55, 0.58, 1)
    cr.fill()


class DeviceIcon(Gtk.DrawingArea):
    def __init__(self, kind):
        super().__init__()
        self._kind = kind
        self.set_size_request(200, 150)

    def do_draw(self, cr):
        draw = draw_laptop if self._kind == "laptop" else draw_pc
        draw(cr, self.get_allocated_width(), self.get_allocated_height())
        return False


class Lights(Gtk.DrawingArea):
    def __init__(self, on_close):
        super().__init__()
        self._on_close = on_close
        self.set_size_request(54, 14)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._press)

    def _press(self, _w, ev):
        if ev.x < 14:
            self._on_close()
            return True
        return False

    def do_draw(self, cr):
        colors = [(1.0, 0.373, 0.341, 1.0), (1, 1, 1, 0.22), (1, 1, 1, 0.22)]
        for i, c in enumerate(colors):
            cr.arc(7 + 20 * i, 7, 6, 0, 2 * math.pi)
            if i and PAL is THEMES["light"]:
                c = (0, 0, 0, 0.18)
            cr.set_source_rgba(*c)
            cr.fill()
        return False


def sh(cmd, timeout=2.0):
    try:
        env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, env=env)
        return r.stdout.strip()
    except Exception:
        return ""


def read(path):
    try:
        with open(path, errors="ignore") as f:
            return f.read().strip()
    except OSError:
        return ""


def spawn(cmd):
    subprocess.Popen(cmd, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def add_class(w, *names):
    ctx = w.get_style_context()
    for n in names:
        ctx.add_class(n)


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


def device_kind():
    if ICON in ("laptop", "desktop"):
        return ICON
    try:
        chassis = int(read("/sys/class/dmi/id/chassis_type"))
    except ValueError:
        chassis = 0
    if chassis in LAPTOP_CHASSIS:
        return "laptop"
    if chassis in DESKTOP_CHASSIS:
        return "desktop"
    if read("/sys/class/dmi/id/product_name").startswith("MacBook"):
        return "laptop"
    if glob.glob("/sys/class/power_supply/BAT*"):
        return "laptop"
    return "desktop"


def short_vendor(name):
    low = name.lower()
    for key, short in VENDOR_SHORT:
        if key in low:
            return short
    name = re.sub(r",?\s*(co\.?,?\s*ltd\.?|inc\.?|corporation|corp\.?|limited|gmbh)\b\.?", "", name,
                  flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" ,.")


def model_info(kind):
    raw_vendor = read("/sys/class/dmi/id/sys_vendor")
    vendor = "" if raw_vendor in JUNK else short_vendor(raw_vendor)
    product = read("/sys/class/dmi/id/product_name")
    board = read("/sys/class/dmi/id/board_name")
    if product in APPLE_MODELS:
        return APPLE_MODELS[product]
    generic = "Laptop" if kind == "laptop" else "PC"
    if product in JUNK or BOARD_CODE.match(product):
        extra = board if board not in JUNK and board != product else ""
        return (generic, " ".join(p for p in [vendor, extra] if p))
    sub = vendor if vendor and vendor.lower() not in product.lower() else ""
    return (product, sub)


def cpu_text():
    name = ""
    threads = 0
    cores = set()
    phys = ""
    for line in read("/proc/cpuinfo").splitlines():
        if ":" not in line:
            continue
        k, v = (s.strip() for s in line.split(":", 1))
        if k == "model name" and not name:
            name = v
        elif k == "processor":
            threads += 1
        elif k == "physical id":
            phys = v
        elif k == "core id":
            cores.add((phys, v))
    if not name:
        name = sh("uname -p") or "Unknown"
    name = re.sub(r"\((R|TM|r|tm)\)", "", name)
    name = re.sub(r"\s+CPU\b", "", name)
    name = re.sub(r"\s+Processor\b", "", name)
    name = re.sub(r"(\d)\s*GHz", r"\1 GHz", name)
    name = re.sub(r"\s+", " ", name).strip()
    count = len(cores) or threads
    word = CORE_WORDS.get(count, str(count)) if count else ""
    freq = ""
    if "@" in name:
        name, freq = (s.strip() for s in name.split("@", 1))
    parts = [freq, f"{word}-Core" if word else "", name]
    return " ".join(p for p in parts if p)


def memory_text():
    kb = 0
    for line in read("/proc/meminfo").splitlines():
        if line.startswith("MemTotal"):
            kb = int(re.sub(r"\D", "", line))
            break
    if not kb:
        return ""
    gb = kb / 1024.0 / 1024.0
    size = next((s for s in MEMORY_SIZES if s >= gb), round(gb))
    out = sh("dmidecode -t memory 2>/dev/null || sudo -n dmidecode -t memory 2>/dev/null", timeout=2.5)
    mem_type = ""
    speed = ""
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("Type:") and not mem_type:
            val = s.split(":", 1)[1].strip()
            if val and val not in ("Unknown", "Other", "<OUT OF SPEC>"):
                mem_type = val
        elif s.startswith("Speed:") and not speed:
            m = re.search(r"(\d+)\s*(MT/s|MHz)", s)
            if m:
                speed = f"{m.group(1)} MHz"
    return " ".join(p for p in [f"{size} GB", speed, mem_type] if p)


def graphics_text():
    if not shutil.which("lspci"):
        return ""
    names = []
    for line in sh("lspci").splitlines():
        if re.search(r"VGA compatible controller|3D controller|Display controller", line):
            part = line.split(": ", 1)[-1]
            part = re.sub(r"\(rev [0-9a-fA-F]+\)", "", part)
            part = part.replace(" Corporation", "").replace("Advanced Micro Devices, Inc.", "AMD")
            part = re.sub(r"\s+", " ", part).strip()
            if part:
                names.append(part)
    return " + ".join(names[:2])


def disk_text():
    src = sh("findmnt -no SOURCE /")
    src = re.sub(r"\[.*\]$", "", src).strip()
    if not src:
        return ""
    for line in sh(f"lsblk -sno MODEL {shlex.quote(src)}").splitlines():
        line = line.strip()
        if line:
            return line
    return os.path.basename(src)


def serial_text():
    for cmd in ("cat /sys/class/dmi/id/product_serial 2>/dev/null",
                "sudo -n cat /sys/class/dmi/id/product_serial 2>/dev/null"):
        val = sh(cmd, timeout=1.5)
        if val and val not in JUNK:
            return val
    return "Unavailable"


def os_text():
    pretty = ""
    for line in read("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            pretty = line.split("=", 1)[1].strip().strip('"')
            break
    kernel = sh("uname -r")
    return " ".join(p for p in [pretty or "Linux", kernel] if p)


def uptime_text():
    try:
        s = int(float(read("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        return ""
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def collect():
    kind = device_kind()
    title, subtitle = model_info(kind)
    rows = [
        ("Processor", cpu_text()),
        ("Memory", memory_text()),
        ("Graphics", graphics_text()),
        ("Startup disk", disk_text()),
        ("Serial number", serial_text()),
        ("OS", os_text()),
    ]
    up = uptime_text()
    who = f"{getpass.getuser()}@{os.uname().nodename}"
    return {
        "kind": kind,
        "title": TITLE or title,
        "subtitle": SUBTITLE if SUBTITLE is not None else subtitle,
        "rows": [(k, v) for k, v in rows if v],
        "foot": [who, f"Uptime {up}" if up else ""],
    }


def first_cmd(*candidates):
    for c in candidates:
        if shutil.which(c):
            return c
    return None


def more_cmd():
    tool = first_cmd("fastfetch", "neofetch", "screenfetch")
    if not tool or not shutil.which(MORE_INFO_TERMINAL.split()[0]):
        return None
    return f"{MORE_INFO_TERMINAL} bash -c '{tool}; echo; read -n1 -s -r'"


class AboutPC(Gtk.Window):
    def __init__(self, info):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title("About This PC")
        self.set_resizable(False)
        self.set_app_paintable(True)
        vis = self.get_screen().get_rgba_visual()
        if vis:
            self.set_visual(vis)
        self.set_decorated(False)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("key-press-event", self._on_key)
        self.connect("button-press-event", self._on_press)
        self.connect("map-event", self._on_map)

        box = SqBox(CORNER_RADIUS, PAL["panel"], PAL["panel-border"], border_w=1.0, n=2.0,
                    orientation=Gtk.Orientation.VERTICAL, spacing=0)
        add_class(box, "panelbox")
        box.set_size_request(WIDTH, -1)
        self.add(box)

        lights = Lights(self.quit)
        lights.set_halign(Gtk.Align.START)
        lights.set_margin_top(14)
        lights.set_margin_start(14)
        box.pack_start(lights, False, False, 0)

        icon = DeviceIcon(info["kind"])
        icon.set_halign(Gtk.Align.CENTER)
        icon.set_margin_top(2)
        box.pack_start(icon, False, False, 0)

        title = Gtk.Label(label=info["title"])
        add_class(title, "title")
        title.set_margin_top(6)
        box.pack_start(title, False, False, 0)

        if info["subtitle"]:
            sub = Gtk.Label(label=info["subtitle"])
            add_class(sub, "subtitle")
            sub.set_margin_top(2)
            box.pack_start(sub, False, False, 0)

        grid = Gtk.Grid(column_spacing=10, row_spacing=4)
        grid.set_halign(Gtk.Align.CENTER)
        grid.set_margin_top(24)
        grid.set_margin_start(16)
        grid.set_margin_end(16)
        for i, (k, v) in enumerate(info["rows"]):
            kl = Gtk.Label(label=k, xalign=1.0, yalign=0.0)
            add_class(kl, "key")
            kl.set_halign(Gtk.Align.END)
            kl.set_valign(Gtk.Align.START)
            vl = Gtk.Label(label=v, xalign=0.0, yalign=0.0)
            add_class(vl, "val")
            vl.set_line_wrap(True)
            vl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
            vl.set_max_width_chars(26)
            vl.set_halign(Gtk.Align.START)
            vl.set_valign(Gtk.Align.START)
            grid.attach(kl, 0, i, 1, 1)
            grid.attach(vl, 1, i, 1, 1)
        box.pack_start(grid, False, False, 0)

        cmd = more_cmd()
        if cmd:
            btn = Gtk.Button.new_with_label("More Info\u2026")
            add_class(btn, "more")
            btn.set_halign(Gtk.Align.CENTER)
            btn.set_margin_top(20)
            btn.connect("clicked", lambda *_: (spawn(cmd), self.quit()))
            box.pack_start(btn, False, False, 0)

        for i, text in enumerate(info["foot"]):
            if not text:
                continue
            lbl = Gtk.Label(label=text)
            add_class(lbl, "foot")
            lbl.set_margin_top(18 if i == 0 else 1)
            box.pack_start(lbl, False, False, 0)
        spacer = Gtk.Box()
        spacer.set_size_request(-1, 18)
        box.pack_start(spacer, False, False, 0)

    def _on_press(self, _w, ev):
        if ev.button != 1:
            return False
        self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
        return True

    def _on_map(self, *_):
        # SwayFX only knows about the window a moment after it maps; retry a few
        # times so the rounded corners are applied even when the system is busy
        for ms in (60, 350, 900, 1800, 3500):
            GLib.timeout_add(ms, self._effects)
        return False

    def _effects(self):
        window_effects()
        return False

    def _on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.quit()
        return False

    def quit(self, *_):
        Gtk.main_quit()


def window_effects():
    if not BLUR_SWAYFX or not shutil.which("swaymsg"):
        return
    fx = f"floating enable, border none, blur enable, corner_radius {CORNER_RADIUS}, shadows disable"
    # match by PID (works whatever app_id the window ends up with) and by app_id
    spawn(f"swaymsg '[pid={os.getpid()}] {fx}'")
    spawn(f"swaymsg '[app_id=\"{APP_ID}\"] {fx}'")


def window_rules():
    if not BLUR_SWAYFX or not shutil.which("swaymsg"):
        return
    rule = (f"for_window [pid={os.getpid()}] floating enable, border none, blur enable, "
            f"corner_radius {CORNER_RADIUS}, shadows disable")
    try:
        subprocess.run(["swaymsg", rule], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        pass


def main():
    single_instance()
    provider = Gtk.CssProvider()
    provider.connect("parsing-error",
                     lambda _p, sec, err: sys.stderr.write(f"CSS: {sec.get_start_line()}: {err.message}\n"))
    try:
        provider.load_from_data(build_css())
    except GLib.Error as e:
        sys.stderr.write(f"CSS error: {e.message}\n")
    Gtk.StyleContext.add_provider_for_screen(
        Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    win = AboutPC(collect())
    window_rules()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, win.quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, win.quit)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
