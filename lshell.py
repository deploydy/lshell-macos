#!/usr/bin/env python3
from __future__ import annotations

import argparse
import math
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
except ImportError:
    ZoneInfo = None
    available_timezones = None

VERSION = "1.7"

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


FX = {"on": False, "sel_at": 0.0, "msg_at": 0.0}


def progress(since: float, duration: float) -> float:
    if not FX["on"]:
        return 1.0
    x = min(1.0, max(0.0, (time.monotonic() - since) / duration))
    return 1 - (1 - x) ** 3


def pulse(period: float = 1.8) -> float:
    return (1 - math.cos(time.monotonic() * 2 * math.pi / period)) / 2 if FX["on"] else 0.0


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
            pos = x / (LOGO_W - 1) * 0.8 + r / 5 * 0.2
            if FX["on"]:
                now = time.monotonic()
                pos = 1 - abs((pos * 0.7 + now * 0.18) % 2 - 1)
                glint = max(0.0, 1 - abs(x + r * 1.5 - (now % 3.2) * 42) / 5)
                col = lerp(grad(pos), WHITE, glint * 0.85)
            else:
                col = grad(pos)
            if ch != "█":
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
    out(f"{ESC}[?2026h{ESC}[H{body}{ESC}[J{ESC}[?2026l")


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
MAX_TZ = 8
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
TINT_RE = re.compile(r"(window#waybar\s*\{[^}]*?background-color:\s*rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*)([0-9.]+)(\s*\))", re.S)
TINT_MIN, TINT_MAX, TINT_STEP = 0.0, 1.0, 0.05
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
    text = path.read_text(encoding="utf-8")
    span = clock_block(text)
    if span is None:
        return None
    m = CLOCK_FMT_RE.search(text, span[0], span[1])
    if m is None:
        return "24"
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


def style_path(cfg: Path) -> Path:
    return cfg.with_name("style.css")


def read_tint(cfg: Path) -> float | None:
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
    b = fg(lerp(accent, WHITE, pulse() * 0.55)) if selected else fg(DARK)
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
    travel = progress(FX["sel_at"], 0.45) if selected else 1.0
    row_i = round((1 - travel) * 4) if pos == "top" else round(travel * 4)
    preview = [fill] * 5
    preview[row_i] = bar_row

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

    if rows >= 38 and cols >= LOGO_W + 4:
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

    tint = state.get("tint")
    tint_text = f"{fg(CYAN)}{tint:.2f}{RESET} {fg(GRAY)}(lower = more transparent){RESET}" if tint is not None \
        else f"{fg(GRAY)}no rgba() background in style.css{RESET}"
    lines += [f"{BOLD}Panel opacity{RESET}  {tint_text}"]

    kind, text = state["msg"]
    colour = {"ok": GREEN, "err": RED, "info": GRAY}[kind]
    colour = lerp(DARK, colour, progress(FX["msg_at"], 0.5))
    lines += ["", f"{fg(colour)}{text}{RESET}" if text else "", ""]
    lines.append(f"{key_hint('←/→')} {fg(GRAY)}select{RESET}   {key_hint('Enter')} {fg(GRAY)}apply{RESET}   "
                 f"{key_hint('T')}{fg(GRAY)}/{RESET}{key_hint('B')} {fg(GRAY)}top/bottom{RESET}   "
                 f"{key_hint('C')} {fg(GRAY)}timezone{RESET}   "
                 f"{key_hint('F')} {fg(GRAY)}12/24h{RESET}   "
                 f"{key_hint('Q')} {fg(GRAY)}quit{RESET}")
    lines.append(f"{key_hint('I')} {fg(GRAY)}backlight on/off{RESET}   "
                 f"{key_hint('U')} {fg(GRAY)}increase key{RESET}   "
                 f"{key_hint('D')} {fg(GRAY)}decrease key{RESET}   "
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
    if not FX["on"]:
        for _, fn in steps:
            fn()
        return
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
    info: dict = {"active": None, "tz": None, "kbd": (None, DEFAULT_UP, DEFAULT_DOWN), "tint": None, "clock": None}

    def read():
        info["active"] = read_position(cfg)
        zones = read_timezones(cfg)
        info["tz"] = zones[0] if zones else None
        info["kbd"] = read_kbd_safe(sway)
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
        seen_msg, seen_sel = None, None
        FX["sel_at"] = time.monotonic()
        while True:
            size = shutil.get_terminal_size()
            if state["msg"] != seen_msg:
                seen_msg, FX["msg_at"] = state["msg"], time.monotonic()
            if state["sel"] != seen_sel:
                seen_sel, FX["sel_at"] = state["sel"], time.monotonic()
            if dirty or size != last or (FX["on"] and state["mode"] == "main"):
                redraw()
                dirty, last = False, size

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

            k = term.key(0.05 if FX["on"] else 0.1)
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


def sh(*cmd: str, stdin: str | None = None, timeout: int = 30) -> tuple[bool, str]:
    try:
        p = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "LC_ALL": "C.UTF-8"})
    except FileNotFoundError:
        return False, f"{cmd[0]} не установлен"
    except subprocess.TimeoutExpired:
        return False, f"{cmd[0]} не отвечает"
    return p.returncode == 0, (p.stdout or p.stderr).strip()


def wifi_list() -> tuple[bool, list, str]:
    ok, text = sh("nmcli", "-t", "-f", "IN-USE,SIGNAL,SECURITY,DEVICE,SSID", "device", "wifi", "list")
    if not ok:
        return False, [], text
    nets: dict = {}
    for line in text.splitlines():
        parts = re.split(r"(?<!\\):", line, maxsplit=4)
        if len(parts) != 5 or not parts[4]:
            continue
        used, signal, security, device, ssid = parts
        ssid = re.sub(r"\\(.)", r"\1", ssid)
        if used == "*" or ssid not in nets:
            nets[ssid] = (ssid, used == "*", signal, security not in ("", "--"), device)
    return True, sorted(nets.values(), key=lambda n: (not n[1], -int(n[2] or 0))), ""


def bt_list() -> tuple[bool, bool, list, str]:
    ok, show = sh("bluetoothctl", "show", timeout=5)
    if not ok or "Powered:" not in show:
        return False, False, [], show or "Адаптер Bluetooth не найден"
    devices = []
    for mac, name in re.findall(r"^Device (\S+) (.+)$", sh("bluetoothctl", "devices", timeout=5)[1], re.M)[:25]:
        info = sh("bluetoothctl", "info", mac, timeout=5)[1]
        devices.append((mac, name, "Connected: yes" in info, "Paired: yes" in info))
    return True, "Powered: yes" in show, sorted(devices, key=lambda d: (not d[2], not d[3], d[1])), ""


XKB_NAMES = {"us": "Английский (США)", "gb": "Английский (UK)", "ua": "Украинский", "ru": "Русский",
             "de": "Немецкий", "fr": "Французский", "es": "Испанский", "it": "Итальянский",
             "pl": "Польский", "tr": "Турецкий", "kz": "Казахский", "by": "Белорусский"}
XKB_SWITCH = {"grp:alt_shift_toggle": "Alt + Shift", "grp:win_space_toggle": "Super + Пробел",
              "grp:ctrl_shift_toggle": "Ctrl + Shift", "grp:caps_toggle": "Caps Lock"}
XKB_RE = re.compile(r"\n*# lshell-xkb:start\n.*?# lshell-xkb:end\n?", re.S)


def xkb_value(text: str, key: str) -> list[str]:
    found = re.findall(rf"""^[^#\n]*?\b{key}[ \t]+["']?([^"'\n{{}};]+)""", text, re.M)
    return [v.strip() for v in found[-1].split(",") if v.strip()] if found else []


def write_xkb(path: Path, layouts: list[str], switch: str) -> None:
    text = path.read_text(encoding="utf-8")
    options = [o for o in xkb_value(text, "xkb_options") if not o.startswith("grp:")] + [switch]
    block = (f'# lshell-xkb:start\ninput type:keyboard {{\n    xkb_layout "{",".join(layouts)}"\n'
             f'    xkb_options "{",".join(options)}"\n}}\n# lshell-xkb:end\n')
    backup(path)
    path.write_text(XKB_RE.sub("\n", text).rstrip() + "\n\n" + block, encoding="utf-8")


UI_TEXT = {
    'Окно Wi-Fi': ('Вікно Wi-Fi', 'Wi-Fi window'),
    'Об этом ПК': ('Про цей ПК', 'About This PC'),
    'Как в настройках': ('Як у налаштуваннях', 'Same as Settings'),
    'Анимации окон Sway': ('Анімації вікон Sway', 'Sway window animations'),
    'Выкл': ('Вимк', 'Off'),
    'Терминал': ('Термінал', 'Terminal'),
    'Открыть': ('Відкрити', 'Open'),
    'Цвет аватара': ('Колір аватара', 'Avatar color'),
    'Синяя': ('Синя', 'Blue'),
    'Фиолетовая': ('Фіолетова', 'Purple'),
    'Зелёная': ('Зелена', 'Green'),
    'Красная': ('Червона', 'Red'),
    'Поиск': ('Пошук', 'Search'),
    'Учётная запись': ('Обліковий запис', 'Account'),
    'Основные': ('Загальні', 'General'),
    'Дата и время': ('Дата й час', 'Date & Time'),
    'Клавиатура': ('Клавіатура', 'Keyboard'),
    'Языки ввода': ('Мови введення', 'Input Sources'),
    'Вид': ('Вигляд', 'Appearance'),
    'Пользователь': ('Користувач', 'User'),
    'Компьютер': ('Комп’ютер', 'Computer'),
    'Система': ('Система', 'System'),
    'Ядро': ('Ядро', 'Kernel'),
    'Оболочка': ('Оболонка', 'Shell'),
    'Домашняя папка': ('Домашня тека', 'Home folder'),
    'Положение панели': ('Положення панелі', 'Panel position'),
    'Сверху': ('Зверху', 'Top'),
    'Снизу': ('Знизу', 'Bottom'),
    'Формат времени': ('Формат часу', 'Time format'),
    '24 часа': ('24 години', '24-hour'),
    '12 часов': ('12 годин', '12-hour'),
    'Часовой пояс': ('Часовий пояс', 'Time zone'),
    'Клавиши подсветки': ('Клавіші підсвітки', 'Backlight keys'),
    'Ярче': ('Яскравіше', 'Brighter'),
    'Темнее': ('Темніше', 'Dimmer'),
    'Тема': ('Тема', 'Theme'),
    'Белая': ('Біла', 'White'),
    'Чёрная': ('Чорна', 'Black'),
    'Язык интерфейса': ('Мова інтерфейсу', 'Interface language'),
    'Непрозрачность панели': ('Непрозорість панелі', 'Panel opacity'),
    'Отключить': ('Від’єднати', 'Disconnect'),
    'Подключить': ('Під’єднати', 'Connect'),
    'Сопрячь': ('Спарувати', 'Pair'),
    'Обновить список': ('Оновити список', 'Refresh'),
    'Искать устройства': ('Шукати пристрої', 'Scan for devices'),
    'Сети не найдены': ('Мереж не знайдено', 'No networks found'),
    'Пароль': ('Пароль', 'Password'),
    'Пароль для': ('Пароль для', 'Password for'),
    'Отмена': ('Скасувати', 'Cancel'),
    'Подождите…': ('Зачекайте…', 'Please wait…'),
    'Подключаюсь…': ('Під’єднуюся…', 'Connecting…'),
    '✓ Готово': ('✓ Готово', '✓ Done'),
    '✓ Сохранено': ('✓ Збережено', '✓ Saved'),
    '✓ Подключено': ('✓ Під’єднано', '✓ Connected'),
    '✗ Не получилось': ('✗ Не вдалося', '✗ Failed'),
    '✗ Не удалось подключиться': ('✗ Не вдалося під’єднатися', '✗ Could not connect'),
    '✗ Неизвестный часовой пояс': ('✗ Невідомий часовий пояс', '✗ Unknown time zone'),
    '✗ Нужны две разные клавиши, например F6 и F5': ('✗ Потрібні дві різні клавіші, наприклад F6 і F5', '✗ Use two different keys, e.g. F6 and F5'),
    '✗ Выберите от 1 до 4 языков': ('✗ Оберіть від 1 до 4 мов', '✗ Pick 1 to 4 languages'),
    'Подождите, применяю предыдущее изменение': ('Зачекайте, застосовую попередню зміну', 'Still applying the previous change'),
    'Конфиг Sway не найден': ('Конфіг Sway не знайдено', 'Sway config not found'),
    'Переключение': ('Перемикання', 'Switch with'),
    'Сделать первым': ('Зробити першою', 'Make primary'),
    'Применить': ('Застосувати', 'Apply'),
    'Super + Пробел': ('Super + Пробіл', 'Super + Space'),
    'Английский (США)': ('Англійська (США)', 'English (US)'),
    'Английский (UK)': ('Англійська (UK)', 'English (UK)'),
    'Украинский': ('Українська', 'Ukrainian'),
    'Русский': ('Російська', 'Russian'),
    'Немецкий': ('Німецька', 'German'),
    'Французский': ('Французька', 'French'),
    'Испанский': ('Іспанська', 'Spanish'),
    'Итальянский': ('Італійська', 'Italian'),
    'Польский': ('Польська', 'Polish'),
    'Турецкий': ('Турецька', 'Turkish'),
    'Казахский': ('Казахська', 'Kazakh'),
    'Белорусский': ('Білоруська', 'Belarusian'),
}


UI_TEXT.update({
    'Пароли': ('Паролі', 'Passwords'), 'Мастер-пароль': ('Майстер-пароль', 'Master password'),
    'Повтор (при создании)': ('Повтор (під час створення)', 'Repeat (new vault)'), 'Повтор': ('Повтор', 'Repeat'),
    'Открыть хранилище': ('Відкрити сховище', 'Unlock'), 'Создать хранилище': ('Створити сховище', 'Create vault'),
    'Восстановить мастер-пароль нельзя': ('Відновити майстер-пароль неможливо', 'The master password cannot be recovered'),
    'Минимум 10 символов, поля должны совпадать': ('Мінімум 10 символів, поля мають збігатися', 'At least 10 characters, fields must match'),
    'Неверный пароль или файл повреждён': ('Неправильний пароль або файл пошкоджено', 'Wrong password or damaged file'),
    '+ Добавить': ('+ Додати', '+ Add'), 'Заблокировать': ('Заблокувати', 'Lock'), 'Изменить': ('Змінити', 'Edit'),
    'Название': ('Назва', 'Name'), 'Логин': ('Логін', 'Login'), 'Пароль': ('Пароль', 'Password'), 'Заметка': ('Нотатка', 'Note'),
    'Показать пароль': ('Показати пароль', 'Show password'), 'Сгенерировать': ('Згенерувати', 'Generate'),
    'Сохранить': ('Зберегти', 'Save'), 'Назад': ('Назад', 'Back'), 'Удалить': ('Видалити', 'Delete'),
    'Точно удалить?': ('Точно видалити?', 'Really delete?'), 'Пока пусто': ('Поки порожньо', 'Nothing here yet'),
    'Нужны название и пароль': ('Потрібні назва і пароль', 'Name and password are required'),
    'Файл изменён другой программой, открой заново': ('Файл змінено іншою програмою, відкрий знову', 'Vault changed elsewhere, unlock again'),
    '✓ Скопировано на 30 секунд': ('✓ Скопійовано на 30 секунд', '✓ Copied for 30 seconds'),
    '✗ Установи wl-clipboard': ('✗ Встанови wl-clipboard', '✗ Install wl-clipboard'),
    'Список изменён в другом окне, повтори действие': ('Список змінено в іншому вікні, повтори дію', 'List changed in another window, try again'),
})

def pw_path() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "lshell" / "passwords.json"


def pw_stamp() -> int:
    try:
        return pw_path().stat().st_mtime_ns
    except FileNotFoundError:
        return 0


def pw_load() -> list:
    import json
    try:
        items = json.loads(pw_path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    keys = ("name", "login", "password", "note")
    if not isinstance(items, list) or not all(isinstance(i, dict) and all(isinstance(i.get(k), str) for k in keys) for i in items):
        raise ValueError("passwords.json: bad format")
    return items


def pw_save(items: list) -> None:
    import json
    path = pw_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    if path.exists():
        shutil.copy2(path, path.with_suffix(".bak"))
    os.replace(tmp, path)


def pw_generate(length: int = 20) -> str:
    import secrets, string
    groups = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "!@#$%^&*-_=+?")
    while True:
        value = "".join(secrets.choice("".join(groups)) for _ in range(length))
        if all(set(value) & set(g) for g in groups):
            return value


def run_gui(core, cfg: Path, sway: Path | None, args) -> int:
    import base64
    import getpass
    import os
    import platform
    import pwd
    import shutil
    import subprocess
    import threading
    from html import escape
    from pathlib import Path
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk, Gdk, GdkPixbuf, GLib

    THEMES = {
        "light": dict(bg="rgba(248,248,252,0.72)", side="rgba(255,255,255,0.45)", card="rgba(255,255,255,0.62)", menu="#ffffff",
                      text="#1d1d1f", dim="#6e6e73", line="rgba(0,0,0,0.09)", ctl="rgba(120,120,128,0.18)", shine="rgba(255,255,255,0.9)", accent="#0a84ff", sel="#2a65d9"),
        "dark": dict(bg="rgba(8,8,10,0.74)", side="rgba(70,70,80,0.30)", card="rgba(255,255,255,0.07)", menu="#2c2c2f",
                     text="#f5f5f7", dim="#a1a1a6", line="rgba(255,255,255,0.11)", ctl="rgba(255,255,255,0.14)", shine="rgba(255,255,255,0.24)", accent="#0a84ff", sel="#2a65d9"),
        "blue": dict(bg="rgba(8,18,40,0.78)", side="rgba(50,90,170,0.30)", card="rgba(255,255,255,0.07)", menu="#16233f",
                     text="#f0f5ff", dim="#9db0d4", line="rgba(255,255,255,0.11)", ctl="rgba(255,255,255,0.14)", shine="rgba(255,255,255,0.24)", accent="#3b8bff", sel="#2a65d9"),
        "purple": dict(bg="rgba(24,12,40,0.78)", side="rgba(110,70,170,0.30)", card="rgba(255,255,255,0.07)", menu="#2a1b42",
                     text="#f7f1ff", dim="#b9a6d6", line="rgba(255,255,255,0.11)", ctl="rgba(255,255,255,0.14)", shine="rgba(255,255,255,0.24)", accent="#a66bff", sel="#7c46d6"),
        "green": dict(bg="rgba(8,28,20,0.78)", side="rgba(50,130,95,0.30)", card="rgba(255,255,255,0.07)", menu="#142e24",
                     text="#effcf5", dim="#9cc4b0", line="rgba(255,255,255,0.11)", ctl="rgba(255,255,255,0.14)", shine="rgba(255,255,255,0.24)", accent="#25b877", sel="#1d8a5b"),
        "red": dict(bg="rgba(36,10,14,0.78)", side="rgba(160,60,75,0.30)", card="rgba(255,255,255,0.07)", menu="#3b171d",
                     text="#fff1f2", dim="#d6a6ad", line="rgba(255,255,255,0.11)", ctl="rgba(255,255,255,0.14)", shine="rgba(255,255,255,0.24)", accent="#ff5a6e", sel="#c93a4f"),
    }
    CSS = """
    * { font-family: Inter, "SF Pro Text", Cantarell, sans-serif; font-size: 13px; outline-width: 0; text-shadow: none; -gtk-icon-shadow: none; }
    window { background: transparent; color: {text}; }
    decoration { box-shadow: none; border: none; background: transparent; }
    .glass { background: {bg}; border-radius: 16px; border: 1px solid {shine}; }
    .glass.fx { border-radius: 0; border: none; }
    .side { background: linear-gradient(160deg, {side}, transparent); padding: 12px; margin: 8px; border-radius: 14px; border: 1px solid {line}; box-shadow: inset 0 1px {shine}, 0 4px 14px alpha(black, 0.18); }
    label { color: {text}; } .dim { color: {dim}; font-size: 11px; } .title { font-size: 15px; font-weight: bold; }
    .card { background: {card}; border-radius: 14px; border: 1px solid {line}; box-shadow: inset 0 1px {shine}; }
    .row { padding: 9px 12px; min-height: 26px; } separator { background: {line}; min-height: 1px; margin: 0 12px; }
    list { background: transparent; }
    list row { border-radius: 7px; padding: 5px 7px; transition: all 180ms ease; }
    list row:hover { background: alpha({dim}, 0.15); }
    list row:selected { background: {sel}; } list row:selected label { color: white; }
    entry, button, combobox button { background: {ctl}; color: {text}; border: none; box-shadow: none; border-radius: 7px; min-height: 24px; transition: all 180ms ease; }
    button:hover { background: shade({ctl}, 1.08); } button:active { background: shade({ctl}, 0.9); }
    menu { background: {menu}; border: 1px solid {line}; } menuitem:hover { background: {sel}; }
    radio { min-width: 14px; min-height: 14px; border-radius: 50%; border: 1px solid {line}; background: {ctl}; transition: all 200ms ease; margin-right: 5px; -gtk-icon-source: none; box-shadow: none; }
    radio:checked { background: white; border: 5px solid {accent}; min-width: 6px; min-height: 6px; }
    switch { background: {ctl}; border-radius: 14px; border: none; transition: all 250ms ease; font-size: 0; }
    switch:checked { background: {accent}; }
    switch slider { background: white; border-radius: 50%; min-width: 20px; min-height: 20px; margin: 2px; border: none; box-shadow: 0 1px 3px alpha(black, 0.3); }
    switch image { color: transparent; }
    scale trough { background: {ctl}; border: none; min-height: 4px; } scale highlight { background: {accent}; }
    scale slider { background: white; border-radius: 50%; min-width: 20px; min-height: 20px; box-shadow: 0 1px 4px alpha(black, 0.35); border: none; }
    .light { min-width: 12px; min-height: 12px; padding: 0; border-radius: 50%; }
    .red { background: #ff5f57; } .yellow { background: #febc2e; } .lime { background: #28c840; }
    .nav { background: transparent; border-radius: 50%; min-width: 30px; min-height: 30px; padding: 0; }
    .nav:hover { background: {ctl}; }
    button.primary { background: {accent}; } button.primary label { color: white; }
    .toast { background: {menu}; border: 1px solid {line}; border-radius: 16px; padding: 7px 16px; margin: 10px; }
    """


    GLYPHS = {
        "general": ("#a8a8ad", "#6c6c72", '<circle cx="12" cy="12" r="6" fill="none" stroke="white" stroke-width="2.6" stroke-dasharray="2.4 2.3"/><circle cx="12" cy="12" r="3.6" fill="none" stroke="white" stroke-width="1.8"/>'),
        "time": ("#4db2ff", "#0668e1", '<circle cx="12" cy="12" r="7" fill="none" stroke="white" stroke-width="1.8"/><path d="M12 8v4l3 2" fill="none" stroke="white" stroke-width="1.8" stroke-linecap="round"/>'),
        "keys": ("#5fe07a", "#1fa845", '<rect x="4" y="7" width="16" height="10" rx="2" fill="white"/><path d="M7 10h1M11.5 10h1M16 10h1M8 14h8" stroke="#1fa845" stroke-width="1.7" stroke-linecap="round"/>'),
        "wifi": ("#4db2ff", "#0668e1", '<path d="M5 10.5a10 10 0 0 1 14 0M8 14a6 6 0 0 1 8 0" fill="none" stroke="white" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="17.3" r="1.6" fill="white"/>'),
        "bt": ("#4db2ff", "#0668e1", '<path d="M6 14v-2a6 6 0 0 1 12 0v2" fill="none" stroke="white" stroke-width="1.8"/><rect x="5" y="12" width="4" height="6" rx="1.5" fill="white"/><rect x="15" y="12" width="4" height="6" rx="1.5" fill="white"/>'),
        "lang": ("#4db2ff", "#0668e1", '<circle cx="12" cy="12" r="7" fill="none" stroke="white" stroke-width="1.5"/><ellipse cx="12" cy="12" rx="3.2" ry="7" fill="none" stroke="white" stroke-width="1.3"/><path d="M5 12h14" stroke="white" stroke-width="1.3"/>'),
        "wifimenu": ("#4db2ff", "#0a6be0", '<path d="M4 10a12 12 0 0 1 16 0M7 13.5a7.5 7.5 0 0 1 10 0" fill="none" stroke="white" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="17.5" r="1.8" fill="white"/>'),
        "passwords": ("#ffc44d", "#e08a00", '<circle cx="9" cy="12" r="3.6" fill="none" stroke="white" stroke-width="2"/><path d="M12.5 12H20M17 12v3.5M20 12v3" stroke="white" stroke-width="2" stroke-linecap="round"/>'),
        "about": ("#8e8e93", "#5b5b60", '<rect x="4" y="5" width="16" height="11" rx="2" fill="none" stroke="white" stroke-width="2"/><path d="M8 20h8" stroke="white" stroke-width="2" stroke-linecap="round"/>'),
        "spotlight": ("#ff7ab8", "#c2367f", '<circle cx="11" cy="11" r="5" fill="none" stroke="white" stroke-width="2"/><path d="M15 15l4 4" stroke="white" stroke-width="2" stroke-linecap="round"/>'),
        "look": ("#7d7aff", "#4338ca", '<circle cx="12" cy="12" r="7" fill="none" stroke="white" stroke-width="1.8"/><path d="M12 5a7 7 0 0 1 0 14z" fill="white"/>'),
    }


    def svg_image(body, size):
        loader = GdkPixbuf.PixbufLoader()
        loader.set_size(size, size)
        loader.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="{size}" height="{size}">{body}</svg>'.encode())
        loader.close()
        return Gtk.Image.new_from_pixbuf(loader.get_pixbuf())


    def icon(key):
        top, bottom, glyph = GLYPHS[key]
        return svg_image(f'<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>'
                         f'<rect x="1" y="1" width="22" height="22" rx="6" fill="url(#g)"/>{glyph}', 24)


    def account():
        info = pwd.getpwuid(os.getuid())
        user = getpass.getuser()
        return user, info.pw_gecos.split(",")[0] or user, info


    AVATAR_COLORS = ("#8e8e93", "#0a84ff", "#7d5bed", "#ec4899", "#ff453a", "#ff9f0a", "#28a745", "#0f9b9b")
    avatar_file = Path(GLib.get_user_config_dir()) / "lshell" / "avatar"
    try:
        avatar_color = [avatar_file.read_text().strip()]
    except OSError:
        avatar_color = [AVATAR_COLORS[0]]
    if avatar_color[0] not in AVATAR_COLORS:
        avatar_color[0] = AVATAR_COLORS[0]


    def swatch(color, chosen):
        dot = '<circle cx="12" cy="12" r="4" fill="white"/>' if chosen else ""
        return f'<circle cx="12" cy="12" r="11" fill="{color}"/>{dot}'


    def avatar(size):
        user, name, info = account()
        for path in (f"{info.pw_dir}/.face", f"/var/lib/AccountsService/icons/{user}"):
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 96, 96, False)
                data = base64.b64encode(pix.save_to_bufferv("png", [], [])[1]).decode()
                return svg_image('<clipPath id="c"><circle cx="12" cy="12" r="12"/></clipPath>'
                                 f'<circle cx="12" cy="12" r="12" fill="{avatar_color[0]}"/>'
                                 f'<image width="24" height="24" clip-path="url(#c)" href="data:image/png;base64,{data}"/>', size)
            except GLib.Error:
                pass
        return svg_image(f'<circle cx="12" cy="12" r="12" fill="{avatar_color[0]}"/><text x="12" y="16.5" text-anchor="middle" '
                         f'font-size="12" font-family="sans-serif" fill="white">{escape(name[:1].upper())}</text>', size)


    def account_page():
        user, name, info = account()
        try:
            system = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
        except (OSError, AttributeError):
            system = "Linux"
        rows = [("Пользователь", user), ("Компьютер", platform.node()), ("Система", system),
                ("Ядро", platform.release()), ("Оболочка", info.pw_shell), ("Домашняя папка", info.pw_dir)]
        return card(*[(title, label(value, "dim")) for title, value in rows])


    lang_file = Path(GLib.get_user_config_dir()) / "lshell" / "lang"
    try:
        lang = [lang_file.read_text().strip()]
    except OSError:
        lang = ["ru"]

    def tr(text):
        pair = UI_TEXT.get(text)
        return pair[0 if lang[0] == "uk" else 1] if pair and lang[0] in ("uk", "en") else text

    def box(vertical=False, spacing=8, cls=None, children=()):
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
        if cls:
            b.get_style_context().add_class(cls)
        for c in children:
            b.pack_start(c, False, False, 0)
        return b


    def label(text, cls=None):
        w = Gtk.Label(label=tr(text), xalign=0)
        if cls:
            w.get_style_context().add_class(cls)
        return w


    def button(text, callback, *classes):
        b = Gtk.Button(label=tr(text) if text else None)
        for c in classes:
            b.get_style_context().add_class(c)
        b.connect("clicked", lambda *_: callback())
        return b


    def card(*rows):
        c = box(True, 0, "card")
        for i, (title, widget) in enumerate(rows):
            if i:
                c.pack_start(Gtk.Separator(), False, False, 0)
            r = box(cls="row", children=[label(title) if isinstance(title, str) else title])
            widget.set_valign(Gtk.Align.CENTER)
            r.pack_end(widget, False, False, 0)
            c.pack_start(r, False, False, 0)
        return c


    class Settings(Gtk.Window):
        def __init__(self, core, cfg, sway, args):
            super().__init__(title="lshell")
            self.core, self.cfg, self.sway, self.args = core, cfg, sway, args
            self.syncing, self.busy = False, False
            self.history, self.pos = ["general"], 0
            self.arrows, self.dynamic = [], {}
            self.theme_file = Path(GLib.get_user_config_dir()) / "lshell" / "theme"
            try:
                self.theme = self.theme_file.read_text().strip()
            except OSError:
                self.theme = "dark"
            self.provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
            self.apply_theme(self.theme if self.theme in THEMES else "dark")
            visual = self.get_screen().get_rgba_visual()
            if visual:
                self.set_visual(visual)
            self.connect("map-event", lambda *_: [GLib.timeout_add(delay, self.glass) for delay in (30, 150, 400, 1000)] and False)
            self.set_default_size(720, 520)
            self.set_decorated(False)
            self.build()
            self.sync()
            self.quit_handler = self.connect("destroy", Gtk.main_quit)
            self.set_opacity(0)
            GLib.timeout_add(16, self.fade_in)

        def glass(self):
            if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
                rules = "floating enable, resize set width 720 px height 520 px, move position center, border none, blur enable, shadows enable, corner_radius 16"
                subprocess.run(["swaymsg", f"[pid={os.getpid()}] {rules}"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return False

        def fade_in(self):
            value = min(1, self.get_opacity() + 0.08)
            self.set_opacity(value)
            return value < 1

        def apply_theme(self, name):
            css = CSS
            for key, value in THEMES[name].items():
                css = css.replace("{%s}" % key, value)
            self.provider.load_from_data(css.encode())
            self.theme = name

        def radios(self, options, callback):
            holder, group, items = box(spacing=14), None, {}
            for key, text in options:
                r = Gtk.RadioButton.new_with_label_from_widget(group, tr(text))
                group = group or r
                r.connect("toggled", lambda w, k=key: w.get_active() and not self.syncing and callback(k))
                holder.pack_start(r, False, False, 0)
                items[key] = r
            return holder, items

        def combo(self, values, callback):
            c = Gtk.ComboBoxText.new_with_entry()
            for v in values:
                c.append_text(v)
            entry = c.get_child()
            done = lambda *_: not self.syncing and callback(entry.get_text().strip())
            entry.connect("activate", done)
            c.connect("changed", lambda w: w.get_active() >= 0 and done())
            comp = Gtk.EntryCompletion(model=c.get_model())
            comp.set_text_column(0)
            comp.set_match_func(lambda co, key, it: key in co.get_model()[it][0].lower())
            comp.connect("match-selected", lambda co, m, it: (entry.set_text(m[it][0]), done(), True)[-1])
            entry.set_completion(comp)
            return c

        def language(self):
            combo = Gtk.ComboBoxText()
            for key, name in (("ru", "Русский язык"), ("uk", "Українська мова"), ("en", "English")):
                combo.append(key, name)
            combo.set_active_id(lang[0] if lang[0] in ("uk", "en") else "ru")
            combo.connect("changed", lambda w: GLib.idle_add(self.relaunch, w.get_active_id()))
            return combo

        def relaunch(self, code):
            lang[0] = code
            try:
                lang_file.parent.mkdir(parents=True, exist_ok=True)
                lang_file.write_text(code + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")
            window = Settings(self.core, self.cfg, self.sway, self.args)
            window.show_all()
            window.nav.select_row(window.nav.get_row_at_index(list(window.pages).index("look")))
            self.disconnect(self.quit_handler)
            Gtk.StyleContext.remove_provider_for_screen(Gdk.Screen.get_default(), self.provider)
            self.destroy()
            return False

        def avatar_picker(self):
            holder, self.swatches = box(spacing=2), {}
            for color in AVATAR_COLORS:
                b = Gtk.Button()
                b.get_style_context().add_class("nav")
                image = svg_image(swatch(color, color == avatar_color[0]), 22)
                b.add(image)
                b.connect("clicked", lambda _, c=color: self.set_avatar_color(c))
                holder.pack_start(b, False, False, 0)
                self.swatches[color] = image
            return holder

        def set_avatar_color(self, color):
            avatar_color[0] = color
            for c, image in self.swatches.items():
                image.set_from_pixbuf(svg_image(swatch(c, c == color), 22).get_pixbuf())
            self.avatar_image.set_from_pixbuf(avatar(40).get_pixbuf())
            try:
                avatar_file.parent.mkdir(parents=True, exist_ok=True)
                avatar_file.write_text(color + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")

        def about_page(self):
            holder, items = self.radios([("auto", "Как в настройках"), ("light", "Белая"), ("dark", "Чёрная"), ("blue", "Синяя"),
                                         ("purple", "Фиолетовая"), ("green", "Зелёная"), ("red", "Красная")], self.set_about_theme)
            grid = Gtk.Grid(column_spacing=14, row_spacing=8)
            for i, r in enumerate(holder.get_children()):
                holder.remove(r)
                grid.attach(r, i % 2, i // 2, 1, 1)
            try:
                current = (Path(GLib.get_user_config_dir()) / "lshell" / "aboutpc_theme").read_text().strip()
            except OSError:
                current = "auto"
            self.syncing = True
            items.get(current, items["auto"]).set_active(True)
            self.syncing = False
            path = Path(GLib.get_user_config_dir()) / "waybar" / "aboutpc.py"
            start = button("Открыть", lambda: subprocess.Popen(["python3", str(path)], start_new_session=True))
            return card(("Тема", grid), ("Об этом ПК", start))

        def set_about_theme(self, name):
            path = Path(GLib.get_user_config_dir()) / "lshell" / "aboutpc_theme"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")

        def wifi_page(self):
            holder, items = self.radios([("auto", "Как в настройках"), ("light", "Белая"), ("dark", "Чёрная"), ("blue", "Синяя"),
                                         ("purple", "Фиолетовая"), ("green", "Зелёная"), ("red", "Красная")], self.set_wifi_theme)
            grid = Gtk.Grid(column_spacing=14, row_spacing=8)
            for i, r in enumerate(holder.get_children()):
                holder.remove(r)
                grid.attach(r, i % 2, i // 2, 1, 1)
            try:
                current = (Path(GLib.get_user_config_dir()) / "lshell" / "wifi_theme").read_text().strip()
            except OSError:
                current = "auto"
            self.syncing = True
            items.get(current, items["auto"]).set_active(True)
            self.syncing = False
            path = Path(GLib.get_user_config_dir()) / "wifimenu.py"
            start = button("Открыть", lambda: subprocess.Popen(["python3", str(path)], start_new_session=True))
            return card(("Тема", grid), ("Окно Wi-Fi", start))

        def set_wifi_theme(self, name):
            path = Path(GLib.get_user_config_dir()) / "lshell" / "wifi_theme"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")

        def spotlight_page(self):
            holder, items = self.radios([("light", "Белая"), ("dark", "Чёрная"), ("blue", "Синяя"), ("purple", "Фиолетовая"),
                                         ("green", "Зелёная"), ("red", "Красная"), ("neon", "Терминал")], self.set_spotlight_theme)
            grid = Gtk.Grid(column_spacing=14, row_spacing=8)
            for i, r in enumerate(holder.get_children()):
                holder.remove(r)
                grid.attach(r, i % 3, i // 3, 1, 1)
            try:
                current = (Path(GLib.get_user_config_dir()) / "lshell" / "spotlight_theme").read_text().strip()
            except OSError:
                current = "light"
            self.syncing = True
            items.get(current, items["light"]).set_active(True)
            self.syncing = False
            path = Path(GLib.get_user_config_dir()) / "spotlight.py"
            start = button("Открыть", lambda: subprocess.Popen(["python3", str(path)], start_new_session=True))
            return card(("Тема", grid), ("Spotlight", start))

        def set_spotlight_theme(self, name):
            path = Path(GLib.get_user_config_dir()) / "lshell" / "spotlight_theme"
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")

        def read_sway_ms(self):
            try:
                text = Path(self.sway).read_text()
            except (OSError, TypeError):
                return 0
            found = re.findall(r"^[ \t]*animation_duration_ms[ \t]+(\d+)", text, re.M)
            return int(found[-1]) if found else 0

        def sway_scale(self):
            scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1000, 50)
            scale.set_size_request(200, -1)
            scale.set_value_pos(Gtk.PositionType.LEFT)
            current = self.read_sway_ms()
            scale.set_value(0 if current <= 1 else current)
            scale.connect("format-value", lambda _, v: tr("Выкл") if v < 25 else f"{round(v / 50) * 50} ms")
            for event in ("button-release-event", "key-release-event"):
                scale.connect(event, lambda w, *_: self.set_sway_ms(w.get_value()) and False)
            return scale

        def set_sway_ms(self, value):
            ms = max(1, round(value / 50) * 50)
            try:
                path = Path(self.sway)
                text = path.read_text()
                pattern = re.compile(r"^([ \t]*animation_duration_ms[ \t]+)\d+", re.M)
                if pattern.search(text):
                    text = pattern.sub(lambda m: m.group(1) + str(ms), text)
                else:
                    text = text.rstrip("\n") + f"\nanimation_duration_ms {ms}\n"
                path.write_text(text)
            except (OSError, TypeError) as e:
                self.notify(f"✗ {e}")
                return
            if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
                result = subprocess.run(["swaymsg", f"animation_duration_ms {ms}"],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if result.returncode:
                    self.notify("✗ animation_duration_ms: swaymsg")

        def plain(self, text, cls=None):
            w = Gtk.Label(label=text, xalign=0, ellipsize=3)
            if cls:
                w.get_style_context().add_class(cls)
            return w

        def pw_entry(self, hint, text="", secret=False):
            return Gtk.Entry(placeholder_text=tr(hint), text=text, visibility=not secret, width_chars=24)

        def load_passwords(self):
            try:
                self.pw_seen = pw_stamp()
                self.pw_items = pw_load()
            except (OSError, ValueError) as e:
                return self.fill("passwords", self.plain(f"✗ {e}", "dim"))
            self.pw_list()

        def pw_list(self):
            search = Gtk.SearchEntry(placeholder_text=tr("Поиск"))
            holder = box(True, 0)

            def draw(*_):
                for child in holder.get_children():
                    child.destroy()
                query, rows = search.get_text().lower(), []
                for item in sorted(self.pw_items, key=lambda i: i["name"].lower()):
                    if query not in (item["name"] + item["login"]).lower():
                        continue
                    title = box(True, 0, children=[self.plain(item["name"]), self.plain(item["login"], "dim")])
                    actions = box(spacing=6, children=[
                        button("Логин", lambda i=item: self.pw_copy(i["login"])),
                        button("Пароль", lambda i=item: self.pw_copy(i["password"])),
                        button("Изменить", lambda i=item: self.pw_edit(i))])
                    rows.append((title, actions))
                holder.pack_start(card(*rows) if rows else label("Пока пусто", "dim"), False, False, 0)
                holder.show_all()

            search.connect("changed", draw)
            tools = box(children=[button("+ Добавить", self.pw_edit, "primary")])
            self.fill("passwords", search, holder, tools)
            draw()

        def pw_edit(self, item=None):
            old = item or {}
            keys = (("Название", "name"), ("Логин", "login"), ("Пароль", "password"), ("Заметка", "note"))
            fields = {k: self.pw_entry(title, old.get(k, ""), k == "password") for title, k in keys}
            show = Gtk.Switch()
            show.connect("notify::active", lambda *_: fields["password"].set_visibility(show.get_active()))
            armed = []

            def save():
                new = {k: e.get_text() for k, e in fields.items()}
                if not new["name"] or not new["password"]:
                    return self.notify("✗ " + tr("Нужны название и пароль"))
                self.pw_commit([i for i in self.pw_items if i is not item] + [new])

            def remove():
                if not armed:
                    armed.append(True)
                    return delete.set_label(tr("Точно удалить?"))
                self.pw_commit([i for i in self.pw_items if i is not item])

            delete = button("Удалить", remove)
            tools = [button("Сохранить", save, "primary"),
                     button("Сгенерировать", lambda: fields["password"].set_text(pw_generate())),
                     button("Назад", self.pw_list)]
            if item:
                tools.append(delete)
            self.fill("passwords", card(*[(title, fields[k]) for title, k in keys], ("Показать пароль", show)),
                      box(children=tools))

        def pw_commit(self, items):
            try:
                if pw_stamp() != self.pw_seen:
                    self.notify("✗ " + tr("Список изменён в другом окне, повтори действие"))
                    return self.load_passwords()
                pw_save(items)
                self.pw_seen = pw_stamp()
            except OSError as e:
                return self.notify(f"✗ {e}")
            self.pw_items = items
            self.pw_list()

        def pw_copy(self, text):
            try:
                subprocess.run(["wl-copy"], input=text.encode(), check=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                return self.notify("✗ Установи wl-clipboard")
            self.pw_copied = text
            if self.pw_timer:
                GLib.source_remove(self.pw_timer)
            self.pw_timer = GLib.timeout_add_seconds(30, self.pw_clear)
            self.notify("✓ Скопировано на 30 секунд")

        def pw_clear(self, *_):
            self.pw_timer = 0
            if self.pw_copied is not None:
                try:
                    if subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=3).stdout == self.pw_copied.encode():
                        subprocess.run(["wl-copy", "--clear"], timeout=3)
                except (OSError, subprocess.SubprocessError):
                    pass
                self.pw_copied = None
            return False

        def build(self):
            core = self.core
            self.pw_items, self.pw_copied, self.pw_timer = [], None, 0
            self.connect("destroy", self.pw_clear)
            lights = box(children=[button(None, self.close, "light", "red"), button(None, self.iconify, "light", "yellow"),
                                   button(None, self.maximize, "light", "lime")])
            for b in lights.get_children():
                b.set_valign(Gtk.Align.CENTER)
            search = Gtk.SearchEntry(placeholder_text=tr("Поиск"))
            self.nav = Gtk.ListBox()
            self.pages = {"account": ("Учётная запись",),
                          "wifi": ("Wi-Fi",),
                          "bt": ("Bluetooth",),
                          "general": ("Основные",),
                          "time": ("Дата и время",),
                          "keys": ("Клавиатура",),
                          "lang": ("Языки ввода",),
                          "look": ("Вид",),
                          "spotlight": ("Spotlight",),
                          "passwords": ("Пароли",),
                          "about": ("Об этом ПК",),
                          "wifimenu": ("Окно Wi-Fi",)}
            user, full_name, _ = account()
            for key, (name,) in self.pages.items():
                row = Gtk.ListBoxRow()
                row.key = key
                if key == "account":
                    text = box(True, 0, children=[label(full_name), label(f"{user}@{platform.node()}", "dim")])
                    self.avatar_image = avatar(40)
                    row.add(box(children=[self.avatar_image, text]))
                else:
                    row.add(box(children=[icon(key), label(name)]))
                self.nav.add(row)
            self.nav.set_filter_func(lambda row: search.get_text().lower() in tr(self.pages[row.key][0]).lower())
            search.connect("search-changed", lambda *_: self.nav.invalidate_filter())
            self.nav.connect("row-selected", lambda _, row: row and self.go(row.key))
            side = box(True, 12, "side", [lights, search])
            nav_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            nav_scroll.add(self.nav)
            side.pack_start(nav_scroll, True, True, 0)
            side.set_size_request(210, -1)

            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
            self.target, self.shown, self.fading = "general", "general", False
            pos, self.position = self.radios([("top", "Сверху"), ("bottom", "Снизу")], self.set_position)
            clk, self.clock = self.radios([("24", "24 часа"), ("12", "12 часов")],
                                          lambda m: self.waybar_change(lambda: core.apply_clock(self.cfg, m)))
            self.zone = self.combo(sorted(core.all_zones()), self.set_zone)
            self.kbd = Gtk.Switch()
            self.kbd.connect("notify::active", lambda *_: not self.syncing and self.set_kbd(self.kbd.get_active()))
            self.up = self.combo(core.KEY_PRESETS, lambda _: self.set_kbd(self.kbd.get_active()))
            self.down = self.combo(core.KEY_PRESETS, lambda _: self.set_kbd(self.kbd.get_active()))
            th, self.themes = self.radios([("light", "Белая"), ("dark", "Чёрная"), ("blue", "Синяя"),
                                           ("purple", "Фиолетовая"), ("green", "Зелёная"), ("red", "Красная")], self.set_theme)
            grid = Gtk.Grid(column_spacing=14, row_spacing=8)
            for i, r in enumerate(th.get_children()):
                th.remove(r)
                grid.attach(r, i % 3, i // 3, 1, 1)
            th = grid
            self.tint = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, core.TINT_MIN, core.TINT_MAX, core.TINT_STEP)
            self.tint.set_size_request(200, -1)
            self.tint.set_value_pos(Gtk.PositionType.LEFT)
            self.tint.connect("format-value", lambda _, v: f"{round(v * 100)}%")
            self.tint.connect("button-release-event", lambda *_: self.set_tint())
            self.tint.connect("key-release-event", lambda *_: self.set_tint())
            content = {"account": box(True, 10, children=[account_page(), card(("Цвет аватара", self.avatar_picker()))]),
                       "general": card(("Положение панели", pos)),
                       "time": card(("Формат времени", clk), ("Часовой пояс", self.zone)),
                       "keys": card(("Клавиши подсветки", self.kbd), ("Ярче", self.up), ("Темнее", self.down)),
                       "wifi": box(True, 10), "bt": box(True, 10), "lang": box(True, 10),
                       "look": card(("Тема", th), ("Язык интерфейса", self.language()), ("Непрозрачность панели", self.tint), ("Анимации окон Sway", self.sway_scale())),
                       "spotlight": self.spotlight_page(),
                       "about": self.about_page(),
                       "passwords": box(True, 10),
                       "wifimenu": self.wifi_page()}
            self.dynamic = {k: content[k] for k in ("wifi", "bt", "lang", "passwords")}
            for key, widget in content.items():
                page = box(True, 10, children=[widget])
                page.set_border_width(16)
                scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
                scroll.add(page)
                scroll.show_all()
                self.stack.add_named(scroll, key)
            self.stack.set_visible_child_name(self.shown)

            self.title = label(self.pages["general"][0], "title")
            head = box(children=[self.arrow("M14.5 6l-6 6 6 6", -1), self.arrow("M9.5 6l6 6-6 6", 1), self.title])
            head.set_border_width(10)
            main = box(True, 0, children=[head])
            main.pack_start(self.stack, True, True, 0)
            root = box(spacing=0, cls="glass", children=[side])
            if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
                version = subprocess.run(["swaymsg", "-t", "get_version"], capture_output=True, text=True).stdout
                if "swayfx" in version.lower():
                    root.get_style_context().add_class("fx")
            root.pack_start(main, True, True, 0)

            self.message = label("", "toast")
            self.toast = Gtk.Revealer(transition_duration=250, transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                                      halign=Gtk.Align.CENTER, valign=Gtk.Align.END)
            self.toast.add(self.message)
            overlay = Gtk.Overlay()
            overlay.add(root)
            overlay.add_overlay(self.toast)
            self.add(overlay)
            self.nav.select_row(self.nav.get_row_at_index(list(self.pages).index("general")))

        def fade_page(self):
            value = self.stack.get_opacity()
            if self.target != self.shown:
                value = max(0, value - 0.14)
                if value == 0:
                    self.shown = self.target
                    self.stack.set_visible_child_name(self.shown)
                    self.title.set_text(tr(self.pages[self.shown][0]))
            else:
                value = min(1, value + 0.1)
                self.fading = value < 1
            self.stack.set_opacity(value)
            self.title.set_opacity(value)
            return self.fading

        def go(self, key, record=True):
            if record and key != self.history[self.pos]:
                self.history = self.history[:self.pos + 1] + [key]
                self.pos += 1
            self.target = key
            if key != self.shown and not self.fading:
                self.fading = True
                GLib.timeout_add(16, self.fade_page)
            for arrow, delta in self.arrows:
                arrow.set_opacity(1 if 0 <= self.pos + delta < len(self.history) else 0.35)
            if key in self.dynamic:
                getattr(self, "load_" + key)()

        def arrow(self, path, delta):
            b = Gtk.Button()
            b.get_style_context().add_class("nav")
            color = THEMES[self.theme]["dim"]
            image = svg_image(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>', 20)
            b.add(image)
            b.set_valign(Gtk.Align.CENTER)
            b.connect("clicked", lambda *_: self.step(delta))
            self.arrows.append((b, delta))
            return b

        def background(self, job, done):
            def work():
                result = job()
                GLib.idle_add(lambda: (done(result), False)[1])
            threading.Thread(target=work, daemon=True).start()

        def fill(self, key, *widgets):
            page = self.dynamic[key]
            for child in page.get_children():
                child.destroy()
            for w in widgets:
                page.pack_start(w, False, False, 0)
            page.show_all()

        def act(self, key, *commands, timeout=40):
            def job():
                for cmd in commands:
                    ok, text = sh(*cmd, timeout=timeout)
                    if not ok:
                        return "✗ " + text.splitlines()[-1] if text else "✗ Не получилось"
                return "✓ Готово"
            self.notify("Подождите…")
            self.background(job, lambda text: (self.notify(text), getattr(self, "load_" + key)()))

        def power(self, key, on, command):
            sw = Gtk.Switch(active=on)
            sw.connect("notify::active", lambda *_: self.act(key, command(sw.get_active())))
            return sw

        def load_wifi(self):
            def job():
                return sh("nmcli", "radio", "wifi"), wifi_list()

            def done(result):
                (ok, radio), (listed, nets, error) = result
                if not ok:
                    return self.fill("wifi", label(radio, "dim"))
                on = radio == "enabled"
                widgets = [card(("Wi-Fi", self.power("wifi", on, lambda v: ("nmcli", "radio", "wifi", "on" if v else "off"))))]
                rows = []
                for ssid, used, signal, secure, device in nets if on else []:
                    action = (lambda d=device: self.act("wifi", ("nmcli", "device", "disconnect", d))) if used else \
                             (lambda n=ssid, p=secure: self.join(n, p))
                    name = box(children=[label(f"{'✓ ' if used else ''}{ssid}   {signal}%")])
                    if secure:
                        color = THEMES[self.theme]["text"]
                        name.pack_start(svg_image(f'<rect x="5" y="10.5" width="14" height="10" rx="2.5" fill="{color}"/>'
                                                  f'<path d="M8 11V8a4 4 0 0 1 8 0v3" fill="none" stroke="{color}" stroke-width="2.2"/>', 15), False, False, 0)
                    rows.append((name, button("Отключить" if used else "Подключить", action)))
                if rows:
                    widgets.append(card(*rows))
                elif on:
                    widgets.append(label(error or "Сети не найдены", "dim"))
                widgets.append(button("Обновить список", lambda: self.act("wifi", ("nmcli", "device", "wifi", "rescan"))))
                self.fill("wifi", *widgets)
            self.background(job, done)

        def join(self, ssid, secure):
            def done(result):
                if result[0]:
                    self.notify("✓ Подключено")
                    return self.load_wifi()
                if not secure:
                    return self.notify("✗ " + result[1])
                dialog = Gtk.Dialog(title=ssid, transient_for=self, modal=True)
                dialog.add_buttons(tr("Отмена"), Gtk.ResponseType.CANCEL, tr("Подключить"), Gtk.ResponseType.OK)
                entry = Gtk.Entry(visibility=False, activates_default=True, placeholder_text=tr("Пароль"))
                dialog.set_default_response(Gtk.ResponseType.OK)
                area = dialog.get_content_area()
                area.set_border_width(14)
                area.set_spacing(10)
                area.add(label(tr("Пароль для") + f" «{ssid}»"))
                area.add(entry)
                dialog.show_all()
                answer, password = dialog.run(), entry.get_text()
                dialog.destroy()
                if answer != Gtk.ResponseType.OK or not password:
                    return
                self.notify("Подключаюсь…")
                self.background(lambda: sh("nmcli", "--ask", "--wait", "25", "device", "wifi", "connect", ssid,
                                           stdin=password + "\n", timeout=35),
                                lambda r: (self.notify("✓ Подключено" if r[0] else "✗ Не удалось подключиться"), self.load_wifi()))
            self.notify("Подключаюсь…")
            self.background(lambda: sh("nmcli", "--wait", "20", "device", "wifi", "connect", ssid), done)

        def load_bt(self):
            def done(result):
                ok, on, devices, error = result
                if not ok:
                    return self.fill("bt", label(error, "dim"))
                widgets = [card(("Bluetooth", self.power("bt", on, lambda v: ("bluetoothctl", "power", "on" if v else "off"))))]
                rows = []
                for mac, name, connected, paired in devices if on else []:
                    if connected:
                        cmds, text = [("bluetoothctl", "disconnect", mac)], "Отключить"
                    else:
                        cmds = [] if paired else [("bluetoothctl", "pair", mac), ("bluetoothctl", "trust", mac)]
                        cmds, text = cmds + [("bluetoothctl", "connect", mac)], "Подключить" if paired else "Сопрячь"
                    rows.append((("✓ " if connected else "") + name, button(text, lambda c=cmds: self.act("bt", *c))))
                if rows:
                    widgets.append(card(*rows))
                if on:
                    widgets.append(button("Искать устройства", lambda: self.act("bt", ("bluetoothctl", "--timeout", "8", "scan", "on"))))
                self.fill("bt", *widgets)
            self.background(bt_list, done)

        def load_lang(self):
            if self.sway is None:
                return self.fill("lang", label("Конфиг Sway не найден", "dim"))
            text = self.sway.read_text(encoding="utf-8")
            chosen = xkb_value(text, "xkb_layout") or ["us"]
            current = [o for o in xkb_value(text, "xkb_options") if o in XKB_SWITCH]
            switch = Gtk.ComboBoxText()
            for key, name in XKB_SWITCH.items():
                switch.append(key, tr(name))
            switch.set_active_id(current[0] if current else "grp:alt_shift_toggle")

            def draw():
                rows = []
                for code in chosen + [c for c in XKB_NAMES if c not in chosen]:
                    check = Gtk.CheckButton(active=code in chosen)
                    check.connect("toggled", lambda w, c=code: (chosen.append(c) if w.get_active() else chosen.remove(c), draw()))
                    controls = box(children=[check])
                    if code in chosen[1:]:
                        controls.pack_start(button("Сделать первым", lambda c=code: (chosen.remove(c), chosen.insert(0, c), draw())), False, False, 0)
                        controls.reorder_child(check, 1)
                    rows.append((XKB_NAMES.get(code, code), controls))
                parent = switch.get_parent()
                if parent:
                    parent.remove(switch)
                self.fill("lang", card(("Переключение", switch)), card(*rows), button("Применить", apply))

            def apply():
                if not 1 <= len(chosen) <= 4:
                    return self.notify("✗ Выберите от 1 до 4 языков")
                layouts, key = list(chosen), switch.get_active_id()
                self.sway_change(lambda: (write_xkb(self.sway, layouts, key), (True, "Раскладки сохранены", True))[1])
            draw()

        def step(self, delta):
            if 0 <= self.pos + delta < len(self.history):
                self.pos += delta
                key = self.history[self.pos]
                self.go(key, False)
                self.nav.select_row(self.nav.get_row_at_index(list(self.pages).index(key)))

        def sync(self):
            core, self.syncing = self.core, True
            position = core.read_position(self.cfg)
            clock = core.read_clock_safe(self.cfg)
            for group, value in ((self.position, position), (self.clock, clock), (self.themes, self.theme)):
                if value in group:
                    group[value].set_active(True)
            zones = core.read_timezones(self.cfg)
            self.zone.get_child().set_text(zones[0] if zones else "")
            state, up, down = core.read_kbd_safe(self.sway)
            self.kbd.set_active(state == "on")
            self.up.get_child().set_text(up)
            self.down.get_child().set_text(down)
            tint = core.read_tint_safe(self.cfg)
            self.tint.set_sensitive(tint is not None)
            if tint is not None:
                self.tint.set_value(tint)
            for w in (self.kbd, self.up, self.down):
                w.set_sensitive(self.sway is not None)
            self.syncing = False

        def notify(self, text):
            self.message.set_text(tr(text))
            self.toast.set_reveal_child(True)
            if getattr(self, "timer", 0):
                GLib.source_remove(self.timer)

            def hide():
                self.timer = 0
                self.toast.set_reveal_child(False)
                return False
            self.timer = GLib.timeout_add_seconds(3, hide)

        def run_job(self, job):
            if self.busy:
                self.notify("Подождите, применяю предыдущее изменение")
                self.sync()
                return
            self.busy = True

            def work():
                try:
                    text = job()
                except (OSError, ValueError) as e:
                    text = f"✗ {e}"
                GLib.idle_add(finish, text)

            def finish(text):
                self.busy = False
                self.sync()
                self.notify(text)
                return False
            threading.Thread(target=work, daemon=True).start()

        def change(self, apply, reload):
            def job():
                ok, note, changed = apply()
                if ok and changed and not self.args.no_restart:
                    ok, text = reload()
                    note += f" · {text}"
                return "✓ Сохранено" if ok else "✗ " + note
            self.run_job(job)

        def sway_change(self, apply, reload=None):
            self.change(apply, reload or self.core.reload_sway)

        def waybar_change(self, apply):
            self.change(apply, lambda: self.core.restart_waybar(self.cfg, bool(self.args.config)))

        def set_position(self, value):
            self.waybar_change(lambda: (self.core.write_position(self.cfg, value), (True, "Панель перемещена", True))[1])

        def set_zone(self, text):
            zone = self.core.resolve_zone(text)
            if zone is None:
                self.notify("✗ Неизвестный часовой пояс")
            elif self.core.read_timezones(self.cfg)[:1] != [zone]:
                self.waybar_change(lambda: (self.core.write_timezone(self.cfg, zone), (True, zone, True))[1])

        def set_kbd(self, on):
            up, down = self.up.get_child().get_text().strip(), self.down.get_child().get_text().strip()
            if not (self.core.KEY_RE.match(up) and self.core.KEY_RE.match(down)) or up.lower() == down.lower():
                self.notify("✗ Нужны две разные клавиши, например F6 и F5")
            elif on:
                self.sway_change(lambda: self.core.apply_kbd(self.sway, "on", up, down))
            elif self.core.read_kbd_safe(self.sway)[0] == "on":
                self.sway_change(lambda: self.core.apply_kbd(self.sway, "off", up, down))

        def set_tint(self):
            value = round(self.tint.get_value(), 2)
            if value != self.core.read_tint_safe(self.cfg):
                self.waybar_change(lambda: self.core.apply_tint(self.cfg, value))
            return False

        def set_theme(self, name):
            self.apply_theme(name)
            try:
                self.theme_file.parent.mkdir(parents=True, exist_ok=True)
                self.theme_file.write_text(name + "\n")
            except OSError as e:
                self.notify(f"✗ {e}")


    GLib.set_prgname("lshell-settings")
    if os.environ.get("SWAYSOCK") and shutil.which("swaymsg"):
        rule = (f"for_window [pid={os.getpid()}] floating enable, resize set width 720 px height 520 px, "
                "move position center, border none, blur enable, shadows enable, corner_radius 16")
        subprocess.run(["swaymsg", rule], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Settings(core, cfg, sway, args).show_all()
    Gtk.main()
    return 0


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
    ap.add_argument("--tint", type=float, metavar="ALPHA",
                    help="panel background opacity, 0.0-1.0 (lower = more transparent)")
    ap.add_argument("--sway-config", help="path to the sway config (default: ~/.config/sway/config)")
    ap.add_argument("--no-splash", action="store_true", help="skip the splash screen")
    ap.add_argument("--no-restart", action="store_true", help="do not restart waybar after changes")
    ap.add_argument("--tui", action="store_true", help="use the terminal interface instead of the settings window")
    args = ap.parse_args()

    sway = find_sway_config(args.sway_config)

    if args.kbd or args.kbd_up or args.kbd_down:
        code = run_kbd_cli(sway, args)
        if code != 0 or not (args.position or args.tz or args.clock or args.tint is not None):
            return code

    cfg = find_config(args.config)
    if cfg is None:
        print("Could not find the waybar config. Pass a path: lshell.py -c /path/to/config", file=sys.stderr)
        return 1

    if args.position or args.tz or args.clock or args.tint is not None:
        return run_cli(cfg, args)

    if not args.tui and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
        except (ImportError, ValueError) as e:
            print(f"Settings window unavailable ({e}); install python-gobject and gtk3", file=sys.stderr)
        else:
            return run_gui(sys.modules[__name__], cfg, sway, args)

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
