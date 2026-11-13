#!/usr/bin/env python3
"""
Línea de estado local para Claude Code: modelo, contexto, uso de 5 h y 7 días.

Basada en claude-usage-monitor v0.2.2 de Edward Yi (licencia MIT, ver LICENSE).
A diferencia del original, no lee credenciales, no abre conexiones de red y no
escribe archivos: el uso sale del campo rate_limits que Claude Code le pasa.
"""

import json
import os
import re
import subprocess
import sys
import time

# Force UTF-8 output on Windows
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")


# ── Configuration (env vars) ─────────────────────────────────────
# Set these in your shell profile or in Claude Code's settings.json env block.
# Values: "1" = show, "0" = hide
SHOW_CONTEXT_SIZE = os.environ.get("CQB_CONTEXT_SIZE", "0") == "1"
SHOW_TOKENS = os.environ.get("CQB_TOKENS", "1") == "1"
SHOW_PACE = os.environ.get("CQB_PACE", "0") == "1"
SHOW_RESET = os.environ.get("CQB_RESET", "1") == "1"
SHOW_DURATION = os.environ.get("CQB_DURATION", "1") == "1"
SHOW_BRANCH = os.environ.get("CQB_BRANCH", "1") == "1"
SHOW_COST = os.environ.get("CQB_COST", "0") == "1"
SHOW_REMAINING = os.environ.get("CQB_REMAINING", "0") == "1"
SHOW_BAR = os.environ.get("CQB_BAR", "1") == "1"
# Width budget: an explicit CQB_MAX_WIDTH first, then the real terminal width
# Claude Code exports as COLUMNS, then 80 for Claude Code older than v2.1.153,
# which does not set it. COLUMNS is the only source available: our stdout is
# captured rather than attached to the tty, so tput and get_terminal_size()
# both report a fallback size instead of the terminal's. Each candidate is
# skipped when empty, non-numeric, or non-positive (never blank the line).
MAX_WIDTH = 80
for _candidate in (os.environ.get("CQB_MAX_WIDTH"), os.environ.get("COLUMNS")):
    try:
        _width = int(_candidate)
    except (TypeError, ValueError):
        continue
    if _width > 0:
        MAX_WIDTH = _width
        break

# ── Read stdin ──────────────────────────────────────────────────
raw = sys.stdin.read().strip()
if not raw:
    print("Claude")
    sys.exit(0)

try:
    d = json.loads(raw)
except json.JSONDecodeError:
    print("Claude")
    sys.exit(0)

# ── ANSI colors ─────────────────────────────────────────────────
C = "\033[36m"   # cyan
G = "\033[32m"   # green
Y = "\033[33m"   # yellow
R = "\033[31m"   # red
D = "\033[2m"    # dim
N = "\033[0m"    # reset

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")


def strip_ansi(text):
    """Remove ANSI escape sequences to measure visible width."""
    return _ANSI_RE.sub("", text)


def color_pct(used_pct):
    """Color based on how much quota is USED (high = bad)."""
    if used_pct >= 90:
        return R
    if used_pct >= 70:
        return Y
    return G


# ── Parse session data ──────────────────────────────────────────
model = "Opus"
try:
    model = d["model"]["display_name"]
except (KeyError, TypeError):
    pass

ctx_pct_used = 0
ctx_size = 0
try:
    ctx_pct_used = int(d["context_window"]["used_percentage"] or 0)
    ctx_size = int(d["context_window"]["context_window_size"] or 0)
except (KeyError, TypeError, ValueError):
    pass

in_tok = 0
out_tok = 0
try:
    in_tok = d["context_window"]["total_input_tokens"] or 0
except (KeyError, TypeError):
    pass
try:
    out_tok = d["context_window"]["total_output_tokens"] or 0
except (KeyError, TypeError):
    pass

cost_usd = 0.0
duration_ms = 0
try:
    cost_usd = float(d["cost"]["total_cost_usd"] or 0)
except (KeyError, TypeError, ValueError):
    pass
try:
    duration_ms = int(d["cost"]["total_duration_ms"] or 0)
except (KeyError, TypeError, ValueError):
    pass

proj_dir = ""
proj_name = ""
try:
    proj_dir = d["workspace"]["project_dir"] or ""
    proj_name = os.path.basename(proj_dir)
except (KeyError, TypeError):
    pass

# ── Git branch ──────────────────────────────────────────────────
branch = ""
cwd = os.getcwd()
candidate_dirs = []
if proj_dir:
    candidate_dirs.append(proj_dir)
if cwd and cwd not in candidate_dirs:
    candidate_dirs.append(cwd)

for try_dir in candidate_dirs:
    if not try_dir:
        continue
    try:
        r = subprocess.run(
            ["git", "-C", try_dir, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=2,
        )
        if r.returncode == 0:
            branch = r.stdout.strip()
            if not proj_name:
                proj_name = os.path.basename(try_dir)
            break
    except Exception:
        pass

# ── Helpers ─────────────────────────────────────────────────────
def compact(n):
    n = float(n)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}m".replace(".0m", "m")
    if n >= 1_000:
        return f"{n / 1_000:.1f}k".replace(".0k", "k")
    return str(int(n))


def format_duration(ms):
    if ms >= 3_600_000:
        return f"{ms // 3_600_000}h{(ms // 60_000) % 60}m"
    if ms >= 60_000:
        return f"{ms // 60_000}m{(ms // 1000) % 60}s"
    return f"{ms // 1000}s"


def format_reset(minutes, compact=False):
    """Format reset countdown.

    Carries a second unit so "(1d)" cannot silently mean 47h, and drops that
    unit when it is zero so exact boundaries stay "(2h)" / "(2d)". compact
    keeps only the largest unit, for when the line has to give something back.
    """
    if minutes is None:
        return ""
    m = int(minutes)
    if m >= 1440:
        d, h = m // 1440, (m % 1440) // 60
        return f" {D}({d}d{h}h){N}" if h and not compact else f" {D}({d}d){N}"
    if m >= 60:
        h, mm = m // 60, m % 60
        return f" {D}({h}h{mm}m){N}" if mm and not compact else f" {D}({h}h){N}"
    return f" {D}({m}m){N}"


def gauge_blocks(val):
    """Filled blocks (0-5) for a 0-100 percent gauge.

    Keeps round()'s banker's rounding for the exact .5 ties (10/30/50/70/90
    may land on either neighbour) and adds a single floor: from 10% upward
    the bar never renders fully depleted. round(0.5) -> 0 used to show an
    empty bar at 10% remaining, which reads as "nothing left".
    """
    v = min(100, max(0, val))
    return max(1, round(v / 20.0)) if v >= 10 else 0


def used_pct_str(used_pct):
    """Format used or remaining % with color."""
    if used_pct is None or used_pct == "--":
        return "--"
    used = int(used_pct)
    c = color_pct(used)
    val = 100 - used if SHOW_REMAINING else used
    val = max(0, min(100, val))  # clamp so the displayed number matches the bar fill
    if SHOW_BAR:
        filled = gauge_blocks(val)
        filled_chars = "\u25b0" * filled
        empty_chars = "\u25b1" * (5 - filled)
        bar = f"{c}{filled_chars}{empty_chars}{N} "
    else:
        bar = ""
    return f"{bar}{c}{val}%{N}"


def pace_indicator(used_pct, remain_min, window_min):
    """Show pace: positive = ahead (green), negative = over pace (red). Suppress within +/-10%."""
    if used_pct is None or remain_min is None:
        return ""
    try:
        used = int(used_pct)
        rmin = int(remain_min)
    except (ValueError, TypeError):
        return ""
    if rmin > window_min:
        return ""
    elapsed = window_min - rmin
    if elapsed <= 0:
        return ""
    expected = (elapsed * 100) // window_min
    delta = expected - used
    if delta > 10:
        return f" {G}+{delta}%{N}"
    if delta < -10:
        return f" {R}{delta}%{N}"
    return ""


# ── Usage ───────────────────────────────────────────────────────
def read_usage():
    """Lee el uso de los datos de la sesión. No hace ninguna conexión."""
    limits = d.get("rate_limits")
    if not isinstance(limits, dict):
        return None

    now = time.time()

    def window(name):
        data = limits.get(name)
        if not isinstance(data, dict):
            return None, None
        used, resets_at = data.get("used_percentage"), data.get("resets_at")
        remaining = None
        if isinstance(resets_at, (int, float)):
            remaining = max(0, int((resets_at - now) / 60))
        return used if isinstance(used, (int, float)) else None, remaining

    u5, r5 = window("five_hour")
    u7, r7 = window("seven_day")
    if u5 is None and u7 is None:
        return None
    return {"u5": u5, "u7": u7, "r5": r5, "r7": r7}


# ── Build output ────────────────────────────────────────────────
SEP = " \u2502 "  # │
DIAMOND = "\u25c6"  # ◆

# Context gauge (5 blocks)
ctx_remaining = 100 - ctx_pct_used
ctx_val = ctx_remaining if SHOW_REMAINING else ctx_pct_used
filled = gauge_blocks(ctx_val)
gauge = "\u25b0" * filled + "\u25b1" * (5 - filled)  # ▰▱

# Context size label
if ctx_size >= 1_000_000:
    ctx_label = f"{ctx_size // 1_000_000}M"
else:
    ctx_label = f"{ctx_size // 1000}K"

# Line 1: model, project, branch
line1_parts = [f"{C}{DIAMOND} {model}{N}"]

if proj_name:
    loc = f"{proj_name}/{branch}" if (branch and SHOW_BRANCH) else proj_name
    if len(loc) > 40:
        loc = loc[:39] + "\u2026"
    line1_parts.append(loc)

line1 = SEP.join(line1_parts)

# Line 2: context gauge, quota, duration
# Each segment is (text, priority) - lower priority number = more important (dropped last).
# When the joined line exceeds MAX_WIDTH, the highest-numbered priorities are dropped first.
ctx_color = color_pct(ctx_pct_used)
ctx_str = f"Context: {ctx_color}{gauge}{N} {ctx_val}%"
if SHOW_CONTEXT_SIZE:
    ctx_str += f" of {ctx_label}"

line2_segments = []  # list of (text, priority)
line2_segments.append((ctx_str, 2))

# Token counts
if SHOW_TOKENS and (in_tok or out_tok):
    line2_segments.append((f"\u2191{compact(in_tok)} \u2193{compact(out_tok)}", 4))

# Quota
quota_at = ()
quota_fallbacks = []
usage = read_usage()
if usage:
    u5 = usage["u5"]
    u7 = usage["u7"]
    r5 = usage["r5"]
    r7 = usage["r7"]

    pace5 = pace_indicator(u5, r5, 300) if SHOW_PACE else ""
    pace7 = pace_indicator(u7, r7, 10080) if SHOW_PACE else ""
    quota5 = f"5h: {used_pct_str(u5)}{pace5}"
    quota7 = f"7d: {used_pct_str(u7)}{pace7}"
    reset5 = format_reset(r5) if SHOW_RESET else ""
    reset7 = format_reset(r7) if SHOW_RESET else ""

    shown = []
    if u5 is not None:
        shown.append((quota5, reset5, r5))
    if u7 is not None:
        shown.append((quota7, reset7, r7))
    start = len(line2_segments)
    quota_at = tuple(range(start, start + len(shown)))
    for text, reset, _ in shown:
        line2_segments.append((text + reset, 1))
    if SHOW_RESET:
        quota_fallbacks = [
            tuple(text + format_reset(r, compact=True) for text, _, r in shown),
            tuple(text for text, _, _ in shown),
        ]
else:
    # Claude Code aún no ha enviado datos: llegan tras la primera respuesta.
    line2_segments.append((f"5h: {D}--{N}", 1))
    line2_segments.append((f"7d: {D}--{N}", 1))

# Cost
if SHOW_COST and cost_usd > 0:
    line2_segments.append((f"{D}${cost_usd:.2f}{N}", 4))

# Duration
if SHOW_DURATION:
    # Con etiqueta: sin ella se confundía con la cuenta atrás de los límites «(2h15m)».
    line2_segments.append((f"{D}Sesión: {format_duration(duration_ms)}{N}", 3))

# Drop lowest-priority segments until line fits within MAX_WIDTH
def build_line(segments):
    return SEP.join(text for text, _ in segments)

line2 = build_line(line2_segments)

# Give back countdown detail before sacrificing a whole segment: the gauge is
# the number you act on, and dropping one costs far more than the "(1d16h)" it
# was protecting. Second unit first, then the countdown entirely.
for narrower in quota_fallbacks:
    if len(strip_ansi(line2)) <= MAX_WIDTH:
        break
    for index, text in zip(quota_at, narrower):
        line2_segments[index] = (text, line2_segments[index][1])
    line2 = build_line(line2_segments)

while len(strip_ansi(line2)) > MAX_WIDTH and line2_segments:
    worst = max(range(len(line2_segments)), key=lambda i: line2_segments[i][1])
    line2_segments.pop(worst)
    line2 = build_line(line2_segments)

print(line1)
print(line2)
