#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
lshell — Waybar panel switcher: panel position (top / bottom), clock timezone and 12/24-hour clock.

Usage:
    python3 lshell.py                          # interface with a splash screen
    python3 lshell.py top|bottom|toggle        # apply panel position, no interface
    python3 lshell.py --tz Europe/Kyiv         # set the clock timezone, no interface
    python3 lshell.py --clock 12|24|toggle     # 12-hour (1:43 PM) or 24-hour (13:43) clock
    python3 lshell.py --kbd on|off|toggle
    python3 lshell.py --kbd-up F6 --kbd-down F5
    python3 lshell.py --blur on|off|toggle     # swayfx blur behind the Waybar panel
    python3 lshell.py --tint 0.35              # panel background opacity (Waybar only)
    python3 lshell.py -c ~/my/config           # use another config
    python3 lshell.py --no-splash              # skip the splash screen
    python3 lshell.py --no-restart             # only edit the config

No dependencies: Python 3.9+ standard library only.
"""
from __future__ import annotations

import argparse
import os
import re
import select
import shutil
import subprocess
import sys
import termios
import time
import tty
from datetime import datetime
from functools import lru_cache
from pathlib import Path

try:
    from zoneinfo import ZoneInfo, available_timezones
except ImportError:  # Python < 3.9
    ZoneInfo = None
    available_timezones = None

VERSION = "1.3"

ESC = "\x1b"
RESET = f"{ESC}[0m"
BOLD = f"{ESC}[1m"
TRUECOLOR = os.environ.get("COLORTERM", "").lower() in ("truecolor", "24bit")

CYAN = (0, 229, 255)
VIOLET = (150, 110, 255)
PINK = (255, 105, 200)
WHITE = (236, 240, 255)
GRAY = (130, 138, 160)
DARK = (62, 68, 90)
BAR_BG = (34, 42, 70)
GREEN = (80, 250, 123)
RED = (255, 95, 95)


def _q(v: int) -> int:
    return round(v / 255 * 5)


def fg(c) -> str:
    r, g, b = c
    if TRUECOLOR:
        return f"{ESC}[38;2;{r};{g};{b}m"
    return f"{ESC}[38;5;{16 + 36 * _q(r) + 6 * _q(g) + _q(b)}m"


def bg(c) -> str:
    r, g, b = c
    if TRUECOLOR:
        return f"{ESC}[48;2;{r};{g};{b}m"
    return f"{ESC}[48;5;{16 + 36 * _q(r) + 6 * _q(g) + _q(b)}m"


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def grad(t: float):
    """'Liquid glass' gradient: cyan → violet → pink."""
    t = min(1.0, max(0.0, t))
    if t < 0.5:
        return lerp(CYAN, VIOLET, t * 2)
    return lerp(VIOLET, PINK, (t - 0.5) * 2)


def gradient_text(text: str) -> str:
    n = max(1, len(text) - 1)
    return "".join(fg(grad(i / n)) + ch for i, ch in enumerate(text)) + RESET


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def vlen(s: str) -> int:
    return len(ANSI_RE.sub("", s))


def pad(s: str, width: int) -> str:
    return s + " " * max(0, width - vlen(s))


def mid(s: str, width: int) -> str:
    free = max(0, width - vlen(s))
    left = free // 2
    return " " * left + s + " " * (free - left)


def center(s: str, cols: int) -> str:
    return " " * max(0, (cols - vlen(s)) // 2) + s



_L = ["██╗     ", "██║     ", "██║     ", "██║     ", "███████╗", "╚══════╝"]
_S = ["███████╗", "██╔════╝", "███████╗", "╚════██║", "███████║", "╚══════╝"]
_H = ["██╗  ██╗", "██║  ██║", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"]
_E = ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"]
_GLYPHS = {"L": _L, "S": _S, "H": _H, "E": _E}
LOGO = ["".join(_GLYPHS[ch][i] for ch in "LSHELL") for i in range(6)]
LOGO_W = len(LOGO[0])


def paint_logo(visible: int = 6) -> list[str]:
    out = []
    for r, row in enumerate(LOGO):
        if r >= visible:
            out.append("")
            continue
        s = ""
        for x, ch in enumerate(row):
            if ch == " ":
                s += ch
                continue
            col = grad(x / (LOGO_W - 1) * 0.8 + r / 5 * 0.2)
            if ch != "█":  # letter "shadow" is a bit darker
                col = tuple(int(v * 0.55) for v in col)
            s += fg(col) + ch
        out.append(s + RESET)
    return out


def bar(frac: float, width: int = 36) -> str:
    n = int(round(frac * width))
    s = ""
    for i in range(width):
        if i < n:
            s += fg(grad(i / (width - 1))) + "━"
        else:
            s += fg(DARK) + "━"
    return f"{s}{RESET} {BOLD}{int(frac * 100):3d}%{RESET}"


def out(s: str) -> None:
    sys.stdout.write(s)
    sys.stdout.flush()


def render(lines: list[str]) -> None:
    cols, rows = shutil.get_terminal_size((80, 24))
    top = max(0, (rows - len(lines)) // 2)
    frame = ([""] * top + lines)[:rows]
    body = "\n".join(center(l, cols) + f"{ESC}[K" for l in frame)
    out(f"{ESC}[H{body}{ESC}[J")


class Term:
    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        out(f"{ESC}[?1049h{ESC}[?25l{ESC}[2J")
        return self

    def __exit__(self, *exc):
        out(f"{ESC}[0m{ESC}[?25h{ESC}[?1049l")
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

    def key(self, timeout: float = 0.1, text: bool = False):
        """Return a key name. With text=True, typed text comes back as '\\0' + text."""
        ready, _, _ = select.select([self.fd], [], [], timeout)
        if not ready:
            return None
        data = os.read(self.fd, 64 if text else 8)
        table = {
            b"\x1b[A": "up", b"\x1bOA": "up",
            b"\x1b[B": "down", b"\x1bOB": "down",
            b"\x1b[C": "right", b"\x1bOC": "right",
            b"\x1b[D": "left", b"\x1bOD": "left",
            b"\x1b": "esc", b"\r": "enter", b"\n": "enter",
            b" ": "space", b"\t": "tab", b"\x03": "esc",
            b"\x7f": "backspace", b"\x08": "backspace",
        }
        if text:
            if data in table and data != b" ":
                return table[data]
            if data.startswith(b"\x1b"):
                return None
            try:
                return "\0" + data.decode("utf-8")
            except UnicodeDecodeError:
                return None
        if data in table:
            return table[data]
        try:
            return data.decode("utf-8").lower()
        except UnicodeDecodeError:
            return None


POS_RE = re.compile(r'("position"\s*:\s*")(\w+)(")')
TZ_RE = re.compile(r'("timezones"\s*:\s*\[)(.*?)(\])', re.S)
CLOCK_RE = re.compile(r'"clock"\s*:\s*\{')
MAX_TZ = 8  # how many timezones stay in the clock's cycling list
CLOCK_FMT_RE = re.compile(r'("format"\s*:\s*")([^"]*)(")')
IS12_RE = re.compile(r"%[-_]?[Ilr]|%[pP]")
TIME24_RE = re.compile(r"%[-_]?H(:%M(?::%S)?)")
TIME12_RE = re.compile(r"%[-_]?[Il](:%M(?::%S)?)\s*%[pP]")

HASH = "\x23"
KBD_DEVICE = "*kbd_backlight"
KBD_STEP = 10
DEFAULT_UP = "XF86KbdBrightnessUp"
DEFAULT_DOWN = "XF86KbdBrightnessDown"
KEY_PRESETS = ("XF86KbdBrightnessUp", "XF86KbdBrightnessDown", "$mod+bracketright", "$mod+bracketleft",
               "$mod+F6", "$mod+F5", "F6", "F5")
BLUR_LINE = 'layer_effects "waybar" blur enable; shadows disable'
BLUR_RE = re.compile(r'^\s*layer_effects\s+"waybar"\s+blur\s+enable\b')
TINT_RE = re.compile(r"(window#waybar\s*\{[^}]*?background-color:\s*rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*)([0-9.]+)(\s*\))", re.S)
TINT_MIN, TINT_MAX, TINT_STEP = 0.05, 0.90, 0.05
KEY_RE = re.compile(r"^[A-Za-z0-9_$+\-]+$")
BIND_RE = re.compile(r"^\s*bindsym\s+(?:--\S+\s+)*(\S+)")
OWN_RE = re.compile(r"^\s*bindsym\s+(\S+)\s+exec\s+brightnessctl\s+-d\s+'" + re.escape(KBD_DEVICE)
                    + r"'\s+set\s+(?:(\+)" + str(KBD_STEP) + r"%|" + str(KBD_STEP) + r"%-)\s*$")


def find_config(arg: str | None) -> Path | None:
    if arg:
        p = Path(arg).expanduser()
        return p if p.is_file() else None
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "waybar"
    for name in ("config", "config.jsonc"):
        if (base / name).is_file():
            return base / name
    return None


def backup(path: Path) -> None:
    shutil.copy2(path, path.with_name(path.name + ".bak"))


def read_position(path: Path) -> str | None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("//"):
            continue
        m = POS_RE.search(line)
        if m:
            return m.group(2)
    return None


def write_position(path: Path, pos: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    found = False
    for i, line in enumerate(lines):
        if line.lstrip().startswith("//"):
            continue
        if POS_RE.search(line):
            lines[i] = POS_RE.sub(lambda m: f"{m.group(1)}{pos}{m.group(3)}", line)
            found = True
    if not found:
        for i, line in enumerate(lines):
            if "{" in line and not line.lstrip().startswith("//"):
                lines.insert(i + 1, f'  "position": "{pos}",\n')
                break
    backup(path)
    path.write_text("".join(lines), encoding="utf-8")


def read_timezones(path: Path) -> list[str]:
    m = TZ_RE.search(path.read_text(encoding="utf-8"))
    return re.findall(r'"([^"]+)"', m.group(2)) if m else []


def write_timezone(path: Path, zone: str) -> None:
    """Make `zone` the first (active) entry of the clock's "timezones" list."""
    text = path.read_text(encoding="utf-8")
    m = TZ_RE.search(text)
    if m:
        zones = re.findall(r'"([^"]+)"', m.group(2))
        new = ([zone] + [z for z in zones if z != zone])[:MAX_TZ]
        line_start = text.rfind("\n", 0, m.start()) + 1
        indent = re.match(r"[ \t]*", text[line_start:]).group(0)
        body = "\n" + ",\n".join(f'{indent}  "{z}"' for z in new) + "\n" + indent
        text = text[:m.start(2)] + body + text[m.end(2):]
    else:
        c = CLOCK_RE.search(text)
        if not c:
            raise ValueError('no "clock" module found in the config')
        line_start = text.rfind("\n", 0, c.start()) + 1
        indent = re.match(r"[ \t]*", text[line_start:]).group(0)
        inner = indent + "  "
        insert = f'\n{inner}"timezones": [\n{inner}  "{zone}"\n{inner}],'
        text = text[:c.end()] + insert + text[c.end():]
    backup(path)
    path.write_text(text, encoding="utf-8")


def clock_block(text: str) -> tuple[int, int] | None:
    """Span of the clock module's { ... } block (string- and comment-aware)."""
    c = None
    for cand in CLOCK_RE.finditer(text):
        line_start = text.rfind("\n", 0, cand.start()) + 1
        if "//" not in text[line_start:cand.start()]:
            c = cand
            break
    if c is None:
        return None
    start = c.end() - 1
    depth, j, n, in_str = 0, start, len(text), False
    while j < n:
        ch = text[j]
        if in_str:
            if ch == "\\":
                j += 2
                continue
            if ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "/" and text.startswith("//", j):
            k = text.find("\n", j)
            j = n if k < 0 else k
            continue
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return start, j + 1
        j += 1
    return None


def convert_clock_format(fmt: str, h12: bool) -> str | None:
    """Switch the time part of a clock format between 24-hour and 12-hour. None = no time found."""
    is12 = bool(IS12_RE.search(fmt))
    if h12:
        if is12:
            return fmt
        new = TIME24_RE.sub(r"%I\1 %p", fmt).replace("%R", "%I:%M %p").replace("%T", "%I:%M:%S %p")
        return new if new != fmt else None
    if not is12:
        return fmt if re.search(r"%[-_]?[HkRT]", fmt) else None
    new = TIME12_RE.sub(r"%H\1", fmt).replace("%r", "%T")
    new = re.sub(r"%[-_]?[Il]\s*%[pP]", "%H", new)
    return new if new != fmt else None


def read_clock_hours(path: Path) -> str | None:
    """'12' or '24' for the clock module; None if there is no clock module."""
    text = path.read_text(encoding="utf-8")
    span = clock_block(text)
    if span is None:
        return None
    m = CLOCK_FMT_RE.search(text, span[0], span[1])
    if m is None:
        return "24"  # Waybar's default format is {:%H:%M}
    return "12" if IS12_RE.search(m.group(2)) else "24"


def read_clock_safe(path: Path) -> str | None:
    try:
        return read_clock_hours(path)
    except OSError:
        return None


def write_clock_hours(path: Path, h12: bool) -> None:
    text = path.read_text(encoding="utf-8")
    span = clock_block(text)
    if span is None:
        raise ValueError('no "clock" module found in the config')
    m = CLOCK_FMT_RE.search(text, span[0], span[1])
    if m:
        new = convert_clock_format(m.group(2), h12)
        if new is None:
            raise ValueError("could not find a time (%H:%M) in the clock format — edit it by hand")
        text = text[:m.start(2)] + new + text[m.end(2):]
    else:
        line_start = text.rfind("\n", 0, span[0]) + 1
        indent = re.match(r"[ \t]*", text[line_start:]).group(0)
        fmt = "{:%I:%M %p}" if h12 else "{:%H:%M}"
        text = text[:span[0] + 1] + f'\n{indent}  "format": "{fmt}",' + text[span[0] + 1:]
    backup(path)
    path.write_text(text, encoding="utf-8")


def apply_clock(cfg: Path, mode: str) -> tuple[bool, str, bool]:
    try:
        cur = read_clock_hours(cfg)
    except OSError as e:
        return False, f"Could not read the config: {e}", False
    if cur is None:
        return False, 'No "clock" module found in the config', False
    want = ("24" if cur == "12" else "12") if mode == "toggle" else mode
    if want == cur:
        return True, f"Clock is already in {want}-hour format", False
    try:
        write_clock_hours(cfg, want == "12")
    except ValueError as e:
        return False, f"Could not change the clock: {e}", False
    except OSError as e:
        return False, f"Could not write the config: {e}", False
    return True, f"Clock is now in {want}-hour format", True


def waybar_running() -> bool:
    if not shutil.which("pgrep"):
        return False
    return subprocess.run(["pgrep", "-x", "waybar"], stdout=subprocess.DEVNULL).returncode == 0


def restart_waybar(cfg: Path, custom_cfg: bool) -> tuple[bool, str]:
    if not shutil.which("waybar"):
        return False, "waybar not found in PATH"
    if shutil.which("pkill"):
        subprocess.run(["pkill", "-x", "waybar"], stderr=subprocess.DEVNULL)
        for _ in range(30):
            if not waybar_running():
                break
            time.sleep(0.05)
    cmd = ["waybar"]
    if custom_cfg:
        cmd += ["-c", str(cfg)]
        style = cfg.with_name("style.css")
        if style.is_file():
            cmd += ["-s", str(style)]
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(0.5)
    if waybar_running():
        return True, "Waybar restarted"
    return False, "Waybar failed to start — run waybar in a terminal to check the config"


def find_sway_config(arg: str | None) -> Path | None:
    if arg:
        p = Path(arg).expanduser()
        return p if p.is_file() else None
    p = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "sway" / "config"
    return p if p.is_file() else None


def own_binds(lines: list[str]) -> list[tuple[int, str, str]]:
    found = []
    for i, l in enumerate(lines):
        if l.lstrip().startswith(HASH):
            continue
        m = OWN_RE.match(l)
        if m:
            found.append((i, m.group(1), "up" if m.group(2) else "down"))
    return found


def make_binds(up: str, down: str) -> list[str]:
    return [f"bindsym {up} exec brightnessctl -d '{KBD_DEVICE}' set +{KBD_STEP}%",
            f"bindsym {down} exec brightnessctl -d '{KBD_DEVICE}' set {KBD_STEP}%-"]


def read_kbd(path: Path) -> tuple[str, str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    keys = {d: k for _, k, d in own_binds(lines)}
    up, down = keys.get("up", DEFAULT_UP), keys.get("down", DEFAULT_DOWN)
    return ("on" if len(keys) == 2 else "off"), up, down


def read_kbd_safe(path: Path | None) -> tuple[str | None, str, str]:
    if path is None:
        return None, DEFAULT_UP, DEFAULT_DOWN
    try:
        return read_kbd(path)
    except OSError:
        return None, DEFAULT_UP, DEFAULT_DOWN


def write_kbd(path: Path, enable: bool, up: str, down: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    drop = {i for i, _, _ in own_binds(lines)}
    lines = [l for i, l in enumerate(lines) if i not in drop]
    if enable:
        taken = {m.group(1).lower() for m in (BIND_RE.match(l) for l in lines
                                              if not l.lstrip().startswith(HASH)) if m}
        for key in (up, down):
            if key.lower() in taken:
                raise ValueError(f"{key} is already bound in the sway config")
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    if enable:
        lines += ["\n"] + [b + "\n" for b in make_binds(up, down)]
    backup(path)
    path.write_text("".join(lines), encoding="utf-8")


def reload_sway() -> tuple[bool, str]:
    if not shutil.which("swaymsg"):
        return False, "swaymsg not found in PATH"
    r = subprocess.run(["swaymsg", "reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode == 0:
        return True, "Sway reloaded"
    return False, "Sway reload failed — run swaymsg reload in a terminal to check the config"


def apply_kbd(sway: Path | None, mode: str, up: str | None = None, down: str | None = None) -> tuple[bool, str, bool]:
    if sway is None:
        return False, "Could not find the sway config. Pass a path: --sway-config /path/to/config", False
    try:
        state, cur_up, cur_down = read_kbd(sway)
    except OSError as e:
        return False, f"Could not read the config: {e}", False
    up, down = up or cur_up, down or cur_down
    for key in (up, down):
        if not KEY_RE.match(key):
            return False, f"“{key}” is not a valid key name", False
    if up.lower() == down.lower():
        return False, "Increase and decrease need different keys", False
    want = (state != "on") if mode == "toggle" else mode == "on"
    if want and state == "on" and (up, down) == (cur_up, cur_down):
        return True, "Keyboard backlight binds are already on with these keys", False
    if not want and state != "on":
        return True, "Keyboard backlight binds are already off", False
    try:
        write_kbd(sway, want, up, down)
    except ValueError as e:
        return False, str(e), False
    except OSError as e:
        return False, f"Could not write the config: {e}", False
    if not want:
        return True, "Keyboard backlight binds are now off", True
    note = f"Keyboard backlight binds are now on ({up} up, {down} down)"
    if not shutil.which("brightnessctl"):
        note += " — brightnessctl not found in PATH"
    return True, note, True


def run_kbd_cli(sway: Path | None, args) -> int:
    ok, note, changed = apply_kbd(sway, args.kbd or "on", args.kbd_up, args.kbd_down)
    if not ok:
        print(note, file=sys.stderr)
        return 1
    notes = [note]
    done = True
    if changed and not args.no_restart:
        done, text = reload_sway()
        notes.append(text)
    print(" · ".join(notes))
    return 0 if done else 1


def read_blur(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    return "on" if any(BLUR_RE.match(l) for l in lines) else "off"


def read_blur_safe(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        return read_blur(path)
    except OSError:
        return None


def write_blur(path: Path, enable: bool) -> None:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    lines = [l for l in lines if not BLUR_RE.match(l)]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    if enable:
        lines += ["\n", BLUR_LINE + "\n"]
    backup(path)
    path.write_text("".join(lines), encoding="utf-8")


def apply_blur(sway: Path | None, mode: str) -> tuple[bool, str, bool]:
    if sway is None:
        return False, "Could not find the sway config. Pass a path: --sway-config /path/to/config", False
    try:
        state = read_blur(sway)
    except OSError as e:
        return False, f"Could not read the config: {e}", False
    want = (state != "on") if mode == "toggle" else mode == "on"
    word = "on" if want else "off"
    if want == (state == "on"):
        return True, f"Panel blur is already {word}", False
    try:
        write_blur(sway, want)
    except OSError as e:
        return False, f"Could not write the config: {e}", False
    return True, f"Panel blur is now {word}", True


def run_blur_cli(sway: Path | None, args) -> int:
    ok, note, changed = apply_blur(sway, args.blur)
    if not ok:
        print(note, file=sys.stderr)
        return 1
    notes = [note]
    done = True
    if changed and not args.no_restart:
        done, text = reload_sway()
        notes.append(text)
    print(" · ".join(notes))
    return 0 if done else 1


def style_path(cfg: Path) -> Path:
    return cfg.with_name("style.css")


def read_tint(cfg: Path) -> float | None:
    """Alpha of the panel background in style.css (window#waybar)."""
    style = style_path(cfg)
    if not style.is_file():
        return None
    m = TINT_RE.search(style.read_text(encoding="utf-8"))
    return float(m.group(2)) if m else None


def read_tint_safe(cfg: Path) -> float | None:
    try:
        return read_tint(cfg)
    except (OSError, ValueError):
        return None


def apply_tint(cfg: Path, alpha: float) -> tuple[bool, str, bool]:
    if not TINT_MIN - 1e-9 <= alpha <= TINT_MAX + 1e-9:
        return False, f"Panel opacity must be between {TINT_MIN:.2f} and {TINT_MAX:.2f}", False
    style = style_path(cfg)
    if not style.is_file():
        return False, f"Could not find {style}", False
    try:
        text = style.read_text(encoding="utf-8")
        m = TINT_RE.search(text)
        if not m:
            return False, "No rgba() background-color found in window#waybar in style.css", False
        if abs(float(m.group(2)) - alpha) < 1e-9:
            return True, f"Panel opacity is already {alpha:.2f}", False
        backup(style)
        style.write_text(text[:m.start(2)] + f"{alpha:.2f}" + text[m.end(2):], encoding="utf-8")
    except (OSError, ValueError) as e:
        return False, f"Could not write style.css: {e}", False
    return True, f"Panel opacity is now {alpha:.2f}", True


def suggest_keys(text: str, limit: int = 6) -> list[str]:
    t = text.strip().lower()
    return [k for k in KEY_PRESETS if t in k.lower()][:limit]


ALIASES = {"europe/kyiv": "europe/kiev", "europe/kiev": "europe/kyiv"}


@lru_cache(maxsize=1)
def all_zones() -> tuple[str, ...]:
    zones: set[str] = set()
    if available_timezones:
        try:
            zones = set(available_timezones())
        except Exception:
            zones = set()
    if not zones:
        root = Path("/usr/share/zoneinfo")
        if root.is_dir():
            for p in root.rglob("*"):
                if p.is_file():
                    zones.add(p.relative_to(root).as_posix())
    skip = ("posix/", "right/", "Etc/", "SystemV/")
    return tuple(sorted(z for z in zones
                        if "/" in z and not z.startswith(skip) and "." not in z.rsplit("/", 1)[-1]))


def normalize(text: str) -> str:
    return text.strip().replace(" ", "_").lower()


def resolve_zone(text: str) -> str | None:
    """Exact (case-insensitive) match of 'Continent/City' → canonical zone name."""
    t = normalize(text)
    if not t:
        return None
    lookup = {z.lower(): z for z in all_zones()}
    return lookup.get(t) or lookup.get(ALIASES.get(t, ""))


def suggest(text: str, limit: int = 6) -> list[str]:
    t = normalize(text)
    if not t:
        return []
    ranked = []
    for z in all_zones():
        low = z.lower()
        city = low.rsplit("/", 1)[-1]
        if low.startswith(t):
            rank = 0
        elif city.startswith(t):
            rank = 1
        elif t in low:
            rank = 2
        else:
            continue
        ranked.append((rank, len(city), z))
    ranked.sort()
    return [z for _, _, z in ranked[:limit]]


def zone_time(zone: str | None, h12: bool = False) -> str:
    if not zone or ZoneInfo is None:
        return ""
    try:
        return datetime.now(ZoneInfo(zone)).strftime("%a %I:%M %p %Z" if h12 else "%a %H:%M %Z")
    except Exception:
        return ""


NAMES = {"top": "Top", "bottom": "Bottom"}


def short(path: Path) -> str:
    return str(path).replace(str(Path.home()), "~", 1)


def card(pos: str, selected: bool, active: bool, w: int = 30) -> list[str]:
    inner = w - 2
    accent = grad(0.0 if pos == "top" else 1.0)
    b = fg(accent) if selected else fg(DARK)
    tl, h, tr, v, bl, br = ("╔", "═", "╗", "║", "╚", "╝") if selected else ("╭", "─", "╮", "│", "╰", "╯")

    def edge(l, r, m):
        return f"{b}{l}{m * inner}{r}{RESET}"

    def row(content=""):
        return f"{b}{v}{RESET}{mid(content, inner)}{b}{v}{RESET}"

    title = ("▲  " if pos == "top" else "▼  ") + NAMES[pos]
    tcol = (BOLD + fg(accent)) if selected else fg(GRAY)

    pw = inner - 4
    left_p, right_p = " ● 1 2 3", "us  21:11 "
    gap = max(0, pw - len(left_p) - len(right_p))
    dot = fg(accent if selected else GRAY)
    txt = fg(WHITE if selected else GRAY)
    bar_row = f"{bg(BAR_BG)}{dot} ●{txt} 1 2 3{' ' * gap}us  21:11 {RESET}"
    fill = f"{fg(DARK)}{'░' * pw}{RESET}"
    preview = [bar_row] + [fill] * 4 if pos == "top" else [fill] * 4 + [bar_row]

    if active:
        badge = f"{fg(GREEN)}● active{RESET}"
    elif selected:
        badge = f"{fg(accent)}Enter — apply{RESET}"
    else:
        badge = ""

    return ([edge(tl, tr, h), row(f"{tcol}{title}{RESET}"), row()]
            + [row(p) for p in preview]
            + [row(badge), edge(bl, br, h)])


def key_hint(k: str) -> str:
    return f"{BOLD}{fg(CYAN)}{k}{RESET}"


def build_main(state: dict) -> list[str]:
    cols, rows = shutil.get_terminal_size((80, 24))
    sel, active = state["sel"], state["active"]
    lines: list[str] = []

    if rows >= 30 and cols >= LOGO_W + 4:
        lines += paint_logo()
        lines += [f"{fg(GRAY)}Liquid Shell · panel switcher · v{VERSION}{RESET}", ""]
    else:
        lines += [f"{BOLD}{gradient_text('LSHELL')}{RESET} {fg(GRAY)}· panel{RESET}", ""]

    lines += [f"{BOLD}Waybar panel position{RESET}", f"{fg(GRAY)}{short(state['path'])}{RESET}", ""]

    if cols >= 66:
        a, b = card("top", sel == "top", active == "top"), card("bottom", sel == "bottom", active == "bottom")
        lines += [f"{x}    {y}" for x, y in zip(a, b)]
    else:
        for pos in ("top", "bottom"):
            accent = grad(0.0 if pos == "top" else 1.0)
            mark = f"{fg(accent)}❯{RESET}" if sel == pos else " "
            name = (BOLD + fg(accent) if sel == pos else fg(GRAY)) + ("▲ " if pos == "top" else "▼ ") + NAMES[pos] + RESET
            badge = f"  {fg(GREEN)}● active{RESET}" if active == pos else ""
            lines.append(f"{mark} {name}{badge}")

    tz = state["tz"]
    tz_text = f"{fg(CYAN)}{tz}{RESET} {fg(GRAY)}{zone_time(tz, state.get("clock") == "12")}{RESET}" if tz else f"{fg(GRAY)}system local time{RESET}"
    lines += ["", f"{BOLD}Clock timezone{RESET}  {tz_text}"]
    clk = state.get("clock")
    clk_text = f"{fg(CYAN)}{clk}-hour{RESET}" if clk else f"{fg(GRAY)}no clock module in the config{RESET}"
    lines += [f"{BOLD}Clock format{RESET}  {clk_text}"]

    kbd = state.get("kbd")
    if kbd == "on":
        kbd_text = f"{fg(GREEN)}on{RESET}"
    elif kbd == "off":
        kbd_text = f"{fg(GRAY)}off{RESET}"
    else:
        kbd_text = f"{fg(GRAY)}sway config not found{RESET}"
    lines += [f"{BOLD}Keyboard backlight binds{RESET}  {kbd_text}"]
    if kbd is not None:
        lines.append(f"{fg(GRAY)}up{RESET} {fg(CYAN)}{state['up_key']}{RESET}   {fg(GRAY)}down{RESET} {fg(CYAN)}{state['down_key']}{RESET}")

    blur = state.get("blur")
    if blur == "on":
        blur_text = f"{fg(GREEN)}on{RESET}"
    elif blur == "off":
        blur_text = f"{fg(GRAY)}off{RESET}"
    else:
        blur_text = f"{fg(GRAY)}sway config not found{RESET}"
    lines += [f"{BOLD}Panel blur{RESET}  {blur_text}"]
    tint = state.get("tint")
    tint_text = f"{fg(CYAN)}{tint:.2f}{RESET} {fg(GRAY)}(lower = more blur shows through){RESET}" if tint is not None \
        else f"{fg(GRAY)}no rgba() background in style.css{RESET}"
    lines += [f"{BOLD}Panel opacity{RESET}  {tint_text}"]
    kind, text = state["msg"]
    colour = {"ok": GREEN, "err": RED, "info": GRAY}[kind]
    lines += ["", f"{fg(colour)}{text}{RESET}" if text else "", ""]
    lines.append(f"{key_hint('←/→')} {fg(GRAY)}select{RESET}   {key_hint('Enter')} {fg(GRAY)}apply{RESET}   "
                 f"{key_hint('T')}{fg(GRAY)}/{RESET}{key_hint('B')} {fg(GRAY)}top/bottom{RESET}   "
                 f"{key_hint('C')} {fg(GRAY)}timezone{RESET}   "
                 f"{key_hint('F')} {fg(GRAY)}12/24h{RESET}   "
                 f"{key_hint('Q')} {fg(GRAY)}quit{RESET}")
    lines.append(f"{key_hint('I')} {fg(GRAY)}backlight on/off{RESET}   "
                 f"{key_hint('U')} {fg(GRAY)}increase key{RESET}   "
                 f"{key_hint('D')} {fg(GRAY)}decrease key{RESET}   "
                 f"{key_hint('G')} {fg(GRAY)}blur on/off{RESET}   "
                 f"{key_hint('[')}{fg(GRAY)}/{RESET}{key_hint(']')} {fg(GRAY)}panel opacity{RESET}")
    return lines


def build_key(state: dict) -> list[str]:
    W = 46
    buf = state["buf"]
    word = "increase" if state["key_target"] == "up" else "decrease"
    sug = suggest_keys(buf, 6)
    pick = min(state["pick"], max(0, len(sug) - 1))

    lines = [f"{BOLD}{gradient_text('LSHELL')}{RESET} {fg(GRAY)}· {word} brightness key{RESET}", "",
             f"{BOLD}Type a sway key name{RESET}",
             f"{fg(GRAY)}e.g. XF86KbdBrightnessUp · $mod+F6 · F6{RESET}", ""]

    caret = f"{fg(CYAN)}❯{RESET} {BOLD}{buf}{RESET}{fg(CYAN)}▌{RESET}"
    body = [pad(caret, W), f"{fg(DARK)}{'─' * W}{RESET}"]

    items: list[str] = []
    for i, z in enumerate(sug):
        if i == pick:
            items.append(pad(f"{fg(CYAN)}❯{RESET} {BOLD}{fg(CYAN)}{z}{RESET}", W))
        else:
            items.append(pad(f"  {fg(WHITE)}{z}{RESET}", W))
    items += [" " * W] * (6 - len(items))
    body += items

    lines += body

    kind, text = state["msg"]
    colour = {"ok": GREEN, "err": RED, "info": GRAY}[kind]
    lines += ["", f"{fg(colour)}{text}{RESET}" if text else "", ""]
    lines.append(f"{key_hint('Enter')} {fg(GRAY)}apply{RESET}   {key_hint('Tab')} {fg(GRAY)}complete{RESET}   "
                 f"{key_hint('↑/↓')} {fg(GRAY)}pick{RESET}   {key_hint('Esc')} {fg(GRAY)}back{RESET}")
    return lines


def build_tz(state: dict) -> list[str]:
    W = 46
    buf = state["buf"]
    sug = suggest(buf, 6)
    pick = min(state["pick"], max(0, len(sug) - 1))

    lines = [f"{BOLD}{gradient_text('LSHELL')}{RESET} {fg(GRAY)}· clock timezone{RESET}", "",
             f"{BOLD}Type Continent/City{RESET}",
             f"{fg(GRAY)}e.g. Europe/Kyiv · America/New_York · Asia/Tokyo{RESET}", ""]

    caret = f"{fg(CYAN)}❯{RESET} {BOLD}{buf}{RESET}{fg(CYAN)}▌{RESET}"
    body = [pad(caret, W), f"{fg(DARK)}{'─' * W}{RESET}"]

    items: list[str] = []
    for i, z in enumerate(sug):
        t = zone_time(z, state.get("clock") == "12")
        if i == pick:
            label = f"{fg(CYAN)}❯{RESET} {BOLD}{fg(CYAN)}{z}{RESET}"
        else:
            label = f"  {fg(WHITE)}{z}{RESET}"
        items.append(pad(label, W - 14) + fg(GRAY) + t.rjust(14) + RESET)
    if not buf:
        items = [pad(f"{fg(GRAY)}Start typing a city or a continent…{RESET}", W)]
    elif not sug:
        items = [pad(f"{fg(RED)}No matching timezone{RESET}", W)]
    items += [" " * W] * (6 - len(items))
    body += items

    lines += body

    kind, text = state["msg"]
    colour = {"ok": GREEN, "err": RED, "info": GRAY}[kind]
    lines += ["", f"{fg(colour)}{text}{RESET}" if text else "", ""]
    lines.append(f"{key_hint('Enter')} {fg(GRAY)}apply{RESET}   {key_hint('Tab')} {fg(GRAY)}complete{RESET}   "
                 f"{key_hint('↑/↓')} {fg(GRAY)}pick{RESET}   {key_hint('Esc')} {fg(GRAY)}back{RESET}")
    return lines


def draw_splash(visible: int, label: str, frac: float) -> None:
    cols, rows = shutil.get_terminal_size((80, 24))
    if cols >= LOGO_W + 2 and rows >= 14:
        lines = paint_logo(visible)
        lines += ["", f"{fg(GRAY)}Liquid Shell{RESET}" if visible == 6 else ""]
    else:
        lines = [gradient_text("LSHELL"), ""]
    lines += ["", f"{fg(GRAY)}{label}{RESET}", bar(frac)]
    render(lines)


def splash(steps) -> None:
    for k in range(1, 7):
        draw_splash(k, "", 0.0)
        time.sleep(0.07)
    total = len(steps)
    for i, (label, fn) in enumerate(steps):
        fn()
        for f in range(1, 9):
            draw_splash(6, label, (i + f / 8) / total)
            time.sleep(0.03)
    draw_splash(6, "Done", 1.0)
    time.sleep(0.35)


def run_ui(cfg: Path, sway: Path | None, args) -> int:
    info: dict = {"active": None, "tz": None, "kbd": (None, DEFAULT_UP, DEFAULT_DOWN), "blur": None, "tint": None, "clock": None}

    def read():
        info["active"] = read_position(cfg)
        zones = read_timezones(cfg)
        info["tz"] = zones[0] if zones else None
        info["kbd"] = read_kbd_safe(sway)
        info["blur"] = read_blur_safe(sway)
        info["tint"] = read_tint_safe(cfg)
        info["clock"] = read_clock_safe(cfg)

    steps = [
        ("Looking for the Waybar config…", lambda: time.sleep(0.12)),
        ("Reading panel, timezone and backlight binds…", read),
        ("Checking the Waybar process…", lambda: info.update(running=waybar_running())),
        ("Starting the interface…", lambda: time.sleep(0.12)),
    ]
    custom = bool(args.config)

    with Term() as term:
        if not args.no_splash:
            splash(steps)
        else:
            read()

        active = info["active"]
        state = {
            "mode": "main",
            "sel": active if active in NAMES else "top",
            "active": active,
            "tz": info["tz"],
            "kbd": info["kbd"][0],
            "up_key": info["kbd"][1],
            "down_key": info["kbd"][2],
            "blur": info["blur"],
            "tint": info["tint"],
            "clock": info["clock"],
            "key_target": "up",
            "path": cfg,
            "buf": "",
            "pick": 0,
            "msg": ("info", "" if active in NAMES else f"The config says position “{active}” — pick top or bottom"),
        }

        def redraw():
            if state["mode"] == "tz":
                render(build_tz(state))
            elif state["mode"] == "key":
                render(build_key(state))
            else:
                render(build_main(state))

        def finish(summary: str):
            if args.no_restart:
                state["msg"] = ("ok", f"✓ {summary} (restart waybar to apply)")
                return
            state["msg"] = ("info", "Applying…")
            redraw()
            ok, text = restart_waybar(cfg, custom)
            state["msg"] = ("ok", f"✓ {summary} · {text}") if ok else ("err", f"✗ {text}")

        def kbd_apply(mode, up, down):
            ok, note, changed = apply_kbd(sway, mode, up, down)
            if not ok:
                state["msg"] = ("err", f"✗ {note}")
                return
            st, u, d = read_kbd_safe(sway)
            state["kbd"] = st
            if st == "on":
                state["up_key"], state["down_key"] = u, d
            if not changed:
                state["msg"] = ("info", note)
            elif args.no_restart:
                state["msg"] = ("ok", f"✓ {note} (reload sway to apply)")
            else:
                state["msg"] = ("info", "Applying…")
                redraw()
                done, text = reload_sway()
                state["msg"] = ("ok", f"✓ {note} · {text}") if done else ("err", f"✗ {text}")

        def blur_apply(mode):
            ok, note, changed = apply_blur(sway, mode)
            if not ok:
                state["msg"] = ("err", f"✗ {note}")
                return
            state["blur"] = read_blur_safe(sway)
            if not changed:
                state["msg"] = ("info", note)
            elif args.no_restart:
                state["msg"] = ("ok", f"✓ {note} (reload sway to apply)")
            else:
                state["msg"] = ("info", "Applying…")
                redraw()
                done, text = reload_sway()
                state["msg"] = ("ok", f"✓ {note} · {text}") if done else ("err", f"✗ {text}")

        def clock_apply(mode):
            ok, note, changed = apply_clock(cfg, mode)
            if not ok:
                state["msg"] = ("err", f"✗ {note}")
                return
            state["clock"] = read_clock_safe(cfg)
            if changed:
                finish(note)
            else:
                state["msg"] = ("info", note)

        def tint_adjust(k):
            cur = state["tint"]
            if cur is None:
                state["msg"] = ("err", "✗ No rgba() background-color found in window#waybar in style.css")
                return
            new = round(cur + (TINT_STEP if k == "]" else -TINT_STEP), 2)
            if not TINT_MIN - 1e-9 <= new <= TINT_MAX + 1e-9:
                state["msg"] = ("info", f"Panel opacity is already at the {'maximum' if k == ']' else 'minimum'}")
                return
            ok, note, changed = apply_tint(cfg, new)
            if not ok:
                state["msg"] = ("err", f"✗ {note}")
                return
            state["tint"] = read_tint_safe(cfg)
            if changed:
                finish(note)
            else:
                state["msg"] = ("info", note)

        def set_key(target, chosen):
            up = chosen if target == "up" else state["up_key"]
            down = chosen if target == "down" else state["down_key"]
            if up.lower() == down.lower():
                state["msg"] = ("err", "✗ Increase and decrease need different keys")
            elif state["kbd"] == "on":
                kbd_apply("on", up, down)
            else:
                state["up_key"], state["down_key"] = up, down
                state["msg"] = ("info", "Saved — the keys apply when the binds are turned on")

        last = None
        dirty = True
        while True:
            size = shutil.get_terminal_size()
            if dirty or size != last:
                redraw()
                dirty, last = False, size

            # ── timezone input screen ──
            if state["mode"] == "tz":
                k = term.key(0.1, text=True)
                if k is None:
                    continue
                dirty = True
                sug = suggest(state["buf"], 6)
                pick = min(state["pick"], max(0, len(sug) - 1))
                if k == "esc":
                    state.update(mode="main", buf="", pick=0, msg=("info", ""))
                elif k == "backspace":
                    state["buf"], state["pick"] = state["buf"][:-1], 0
                elif k == "tab":
                    if sug:
                        state["buf"], state["pick"] = sug[pick], 0
                elif k == "up":
                    state["pick"] = max(0, pick - 1)
                elif k == "down":
                    state["pick"] = min(len(sug) - 1, pick + 1) if sug else 0
                elif k == "enter":
                    zone = resolve_zone(state["buf"])
                    if zone is None and sug:
                        zone = sug[pick]
                    if zone is None:
                        state["msg"] = ("err", "✗ Unknown timezone — use the Continent/City form")
                        continue
                    state.update(mode="main", buf="", pick=0)
                    if state["tz"] == zone:
                        state["msg"] = ("info", f"Timezone is already {zone}")
                        continue
                    try:
                        write_timezone(cfg, zone)
                    except (OSError, ValueError) as e:
                        state["msg"] = ("err", f"✗ Could not write the config: {e}")
                        continue
                    state["tz"] = zone
                    finish(f"Timezone is now {zone}")
                elif k.startswith("\0"):
                    typed = "".join(ch for ch in k[1:] if ch.isprintable())
                    if typed:
                        state["buf"] = (state["buf"] + typed)[:40]
                        state["pick"] = 0
                        state["msg"] = ("info", "")
                continue

            if state["mode"] == "key":
                k = term.key(0.1, text=True)
                if k is None:
                    continue
                dirty = True
                sug = suggest_keys(state["buf"], 6)
                pick = min(state["pick"], max(0, len(sug) - 1))
                if k == "esc":
                    state.update(mode="main", buf="", pick=0, msg=("info", ""))
                elif k == "backspace":
                    state["buf"], state["pick"] = state["buf"][:-1], 0
                elif k == "tab":
                    if sug:
                        state["buf"], state["pick"] = sug[pick], 0
                elif k == "up":
                    state["pick"] = max(0, pick - 1)
                elif k == "down":
                    state["pick"] = min(len(sug) - 1, pick + 1) if sug else 0
                elif k == "enter":
                    chosen = state["buf"].strip() or (sug[pick] if sug else "")
                    if not KEY_RE.match(chosen):
                        state["msg"] = ("err", "✗ Use a key name like F6 or $mod+F6")
                        continue
                    target = state["key_target"]
                    state.update(mode="main", buf="", pick=0, msg=("info", ""))
                    set_key(target, chosen)
                elif k.startswith("\0"):
                    typed = "".join(ch for ch in k[1:] if ch.isprintable() and not ch.isspace())
                    if typed:
                        state["buf"] = (state["buf"] + typed)[:40]
                        state["pick"] = 0
                        state["msg"] = ("info", "")
                continue

            # ── main screen ──
            k = term.key(0.1)
            if k is None:
                continue
            if k in ("q", "esc"):
                break
            if k == "c":
                state.update(mode="tz", buf="", pick=0, msg=("info", ""))
                dirty = True
            elif k == "f":
                dirty = True
                clock_apply("toggle")
            elif k == "i":
                dirty = True
                kbd_apply("toggle", state["up_key"], state["down_key"])
            elif k == "g":
                dirty = True
                blur_apply("toggle")
            elif k in ("]", "["):
                dirty = True
                tint_adjust(k)
            elif k in ("u", "d"):
                dirty = True
                if state["kbd"] is None:
                    state["msg"] = ("err", "✗ Could not find the sway config")
                else:
                    state.update(mode="key", key_target="up" if k == "u" else "down", buf="", pick=0,
                                 msg=("info", ""))
            elif k in ("left", "up", "h", "k", "t") and state["sel"] != "top":
                state["sel"], dirty = "top", True
            elif k in ("right", "down", "l", "j", "b") and state["sel"] != "bottom":
                state["sel"], dirty = "bottom", True
            elif k in ("tab", "space"):
                state["sel"] = "bottom" if state["sel"] == "top" else "top"
                dirty = True
            elif k == "enter":
                dirty = True
                sel = state["sel"]
                if sel == state["active"]:
                    state["msg"] = ("info", f"The panel is already at the {NAMES[sel].lower()}")
                    continue
                try:
                    write_position(cfg, sel)
                except OSError as e:
                    state["msg"] = ("err", f"✗ Could not write the config: {e}")
                    continue
                state["active"] = sel
                finish(f"Panel is now at the {NAMES[sel].lower()}")
    return 0


# ───────────────────────── entry point ─────────────────────────

def run_cli(cfg: Path, args) -> int:
    notes: list[str] = []
    changed = False

    if args.tz:
        zone = resolve_zone(args.tz)
        if zone is None:
            near = suggest(args.tz, 5)
            hint = f" Did you mean: {', '.join(near)}?" if near else " Use the Continent/City form, e.g. Europe/Kyiv."
            print(f"Unknown timezone “{args.tz}”.{hint}", file=sys.stderr)
            return 1
        zones = read_timezones(cfg)
        if zones[:1] == [zone]:
            notes.append(f"Timezone is already {zone}")
        else:
            try:
                write_timezone(cfg, zone)
            except (OSError, ValueError) as e:
                print(f"Could not write the config: {e}", file=sys.stderr)
                return 1
            changed = True
            notes.append(f"Timezone is now {zone}")

    if args.position:
        cur = read_position(cfg)
        pos = args.position
        if pos == "toggle":
            pos = "bottom" if cur != "bottom" else "top"
        if pos == cur:
            notes.append(f"The panel is already at the {NAMES[pos].lower()}")
        else:
            try:
                write_position(cfg, pos)
            except OSError as e:
                print(f"Could not write the config: {e}", file=sys.stderr)
                return 1
            changed = True
            notes.append(f"Panel is now at the {NAMES[pos].lower()}")

    if args.clock:
        ok_c, note, ch = apply_clock(cfg, args.clock)
        if not ok_c:
            print(note, file=sys.stderr)
            return 1
        changed = changed or ch
        notes.append(note)

    if args.tint is not None:
        ok_t, note, ch = apply_tint(cfg, round(args.tint, 2))
        if not ok_t:
            print(note, file=sys.stderr)
            return 1
        changed = changed or ch
        notes.append(note)

    ok = True
    if changed and not args.no_restart:
        ok, text = restart_waybar(cfg, bool(args.config))
        notes.append(text)
    print(" · ".join(notes))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Waybar panel switcher: position (top / bottom), clock timezone and 12/24-hour clock.")
    ap.add_argument("position", nargs="?", choices=["top", "bottom", "toggle"],
                    help="apply the panel position right away, without the interface")
    ap.add_argument("--tz", metavar="CONTINENT/CITY",
                    help="set the clock timezone, e.g. Europe/Kyiv or America/New_York")
    ap.add_argument("-c", "--config", help="path to the waybar config (default: ~/.config/waybar/config)")
    ap.add_argument("--clock", choices=["12", "24", "toggle"],
                    help="show the Waybar clock in 12-hour (1:43 PM) or 24-hour (13:43) format")
    ap.add_argument("--kbd", choices=["on", "off", "toggle"],
                    help="add or remove the keyboard backlight binds (brightnessctl) in the sway config")
    ap.add_argument("--kbd-up", metavar="KEY", help="key that raises the keyboard backlight, e.g. F6 or $mod+F6")
    ap.add_argument("--kbd-down", metavar="KEY", help="key that lowers the keyboard backlight, e.g. F5 or $mod+F5")
    ap.add_argument("--blur", choices=["on", "off", "toggle"],
                    help="turn the swayfx blur behind the Waybar panel on or off (layer_effects in the sway config)")
    ap.add_argument("--tint", type=float, metavar="ALPHA",
                    help="panel background opacity, 0.05-0.90 (lower = more of the blurred background shows through)")
    ap.add_argument("--sway-config", help="path to the sway config (default: ~/.config/sway/config)")
    ap.add_argument("--no-splash", action="store_true", help="skip the splash screen")
    ap.add_argument("--no-restart", action="store_true", help="do not restart waybar after changes")
    args = ap.parse_args()

    sway = find_sway_config(args.sway_config)

    if args.kbd or args.kbd_up or args.kbd_down:
        code = run_kbd_cli(sway, args)
        if code != 0 or not (args.position or args.tz or args.blur or args.clock or args.tint is not None):
            return code

    if args.blur:
        code = run_blur_cli(sway, args)
        if code != 0 or not (args.position or args.tz or args.clock or args.tint is not None):
            return code

    cfg = find_config(args.config)
    if cfg is None:
        print("Could not find the waybar config. Pass a path: lshell.py -c /path/to/config", file=sys.stderr)
        return 1

    if args.position or args.tz or args.clock or args.tint is not None:
        return run_cli(cfg, args)

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print("The interface needs a terminal. Without one use: lshell.py top|bottom|toggle, --tz Europe/Kyiv or --clock 12|24",
              file=sys.stderr)
        return 1

    try:
        return run_ui(cfg, sway, args)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
