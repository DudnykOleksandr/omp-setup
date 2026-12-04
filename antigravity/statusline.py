#!/usr/bin/env python3
"""Antigravity CLI (agy) status line: context fill, session tokens, subscription quota.

Layout:  ctx ━━━━━━━━ 14% 149k/1.0M │ in 88k out 61k │ Ultra 5h ━━━━━━━━ 98% (4h48m)  week ━━━━━━━━ 94% (6d11h) │ Claude 5h ━━━━━━━━ 100%  week ━━━━━━━━ 100%
- ctx bar = USED share of the context window (green -> yellow 60% -> red 85%).
- quota bars = REMAINING share of each bucket (green -> yellow <=50% -> red <=20%).
- buckets untouched (100% left) show no reset timer. Gemini buckets come first; the third-party
  ("3p", Claude) group follows, named once at its head.
"""
import json
import sys

BAR_W = 8

# 24-bit palette matching the Windows Terminal "Antigravity Green" scheme: white text, green accents.
GREEN = "38;2;78;201;106"
YELLOW = "38;2;229;192;123"
RED = "38;2;240;96;106"
PLAN = "1;38;2;255;255;255"
GROUP = "1;38;2;86;200;216"
FG = "38;2;232;232;232"
MUTED = "38;2;140;148;170"
TRACK = "38;2;70;76;92"

SEP = f"\033[{TRACK}m │ \033[0m"
WINDOW_ORDER = {"5h": 0, "daily": 1, "weekly": 2, "monthly": 3}
WINDOW_LABEL = {"weekly": "week", "monthly": "month"}
GROUP_LABEL = {"3p": "Claude"}


def ansi(code, text):
    return f"\033[{code}m{text}\033[0m"


def fmt_tokens(n):
    n = float(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 10_000:
        return f"{n / 1_000:.0f}k"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(int(n))


def fmt_duration(sec):
    sec = int(sec or 0)
    if sec <= 0:
        return ""
    days, rem = divmod(sec, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days:
        return f"{days}d{hours}h"
    if hours:
        return f"{hours}h{mins:02d}m"
    return f"{mins}m"


def bar(frac, color):
    frac = min(max(frac, 0.0), 1.0)
    filled = round(frac * BAR_W)
    if frac > 0 and filled == 0:
        filled = 1
    return ansi(color, "━" * filled) + ansi(TRACK, "━" * (BAR_W - filled))


def quota_color(pct_left):
    return RED if pct_left <= 20 else (YELLOW if pct_left <= 50 else GREEN)


def context_part(cw):
    pct = cw.get("used_percentage")
    size = cw.get("context_window_size")
    if not size:
        return None
    pct = float(pct or 0)
    used = round(pct / 100.0 * float(size))
    color = RED if pct >= 85 else (YELLOW if pct >= 60 else GREEN)
    return (
        ansi(MUTED, "ctx ")
        + bar(pct / 100.0, color)
        + " "
        + ansi(color, f"{pct:.0f}%")
        + ansi(MUTED, f" {fmt_tokens(used)}/{fmt_tokens(size)}")
    )


def tokens_part(cw):
    tin, tout = cw.get("total_input_tokens"), cw.get("total_output_tokens")
    if tin is None and tout is None:
        return None
    return ansi(MUTED, f"in {fmt_tokens(tin)} out {fmt_tokens(tout)}")


def bucket_item(label, info):
    frac = info.get("remaining_fraction")
    amount = info.get("remaining_amount")
    if frac is None:
        return ansi(FG, f"{label} {fmt_tokens(amount)}") if amount is not None else None
    pct = float(frac) * 100.0
    color = quota_color(pct)
    text = ansi(FG, label + " ") + bar(float(frac), color) + " " + ansi(color, f"{pct:.0f}%")
    if amount is not None:
        text += ansi(color, f" {fmt_tokens(amount)}")
    if pct < 99.5:
        dur = fmt_duration(info.get("reset_in_seconds"))
        if dur:
            text += ansi(MUTED, f" ({dur})")
    return text


def split_name(name):
    """'gemini-3p-5h' -> ('3p', '5h'); 'gemini-weekly' -> ('', 'weekly')."""
    name = name.removeprefix("gemini-")
    group, _, window = name.rpartition("-")
    return group, window


def quota_parts(data):
    quota = data.get("quota")
    if not isinstance(quota, dict):
        return []
    groups = {}
    for name, info in quota.items():
        if isinstance(info, dict):
            group, window = split_name(name)
            groups.setdefault(group, []).append((window, info))

    parts = []
    for group in sorted(groups, key=lambda g: (g != "", g)):
        buckets = sorted(groups[group], key=lambda b: WINDOW_ORDER.get(b[0], 9))
        items = []
        for window, info in buckets:
            item = bucket_item(WINDOW_LABEL.get(window, window), info)
            if item:
                items.append(item)
        if items:
            head = GROUP_LABEL.get(group, group)
            parts.append((ansi(GROUP, head) + " " if head else "") + "  ".join(items))

    plan = (data.get("plan_tier") or "").removeprefix("Google AI ").strip()
    if plan:
        if parts:
            parts[0] = ansi(PLAN, plan) + " " + parts[0]
        else:
            parts.append(ansi(PLAN, plan))
    return parts


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raw = sys.stdin.read()
    if not raw.strip():
        return
    try:
        data = json.loads(raw)
    except ValueError:
        return

    cw = data.get("context_window") or {}
    parts = [p for p in (context_part(cw), tokens_part(cw)) if p]
    parts += quota_parts(data)
    if parts:
        print(SEP.join(parts))


if __name__ == "__main__":
    main()
