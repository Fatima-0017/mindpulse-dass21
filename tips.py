"""Illustrated "Something to try" activities, one for each result.

Everything is drawn here as SVG in the app's own ink, blue and highlighter yellow. Streamlit
strips inline SVG, so each drawing is embedded as an image. The timer dials are to scale: a full circle is an hour.
"""
from math import cos, pi, sin
from typing import List, Tuple
from urllib.parse import quote

import streamlit as st

from ui import BAND, BLUE, HIGHLIGHT, INK, MUTED, PAGE

# --- BREATHING CURVE ---
# One round lasts ten seconds, so six rounds fill the minute.
ROUND_SECONDS = 10
# (second, how full the lungs are from 0 to 1)
BREATH = [(0, 0.0), (2, 0.72), (2.4, 0.72), (3.2, 1.0), (9.2, 0.0), (10, 0.0)]


def _breath_point(second: float) -> Tuple[float, float]:
    """Position on the drawing at a given second, easing between the points in BREATH."""
    level = 0.0
    for (t0, v0), (t1, v1) in zip(BREATH, BREATH[1:]):
        if t0 <= second <= t1:
            p = (second - t0) / (t1 - t0)
            level = v0 + (v1 - v0) * p * p * (3 - 2 * p)
            break
    return round(20 + second * 60, 1), round(165 - level * 130, 1)


_STEPS = [i * 0.2 for i in range(ROUND_SECONDS * 5 + 1)]
_BREATH_LINE = " ".join(
    "{},{}".format(*_breath_point(s))
    for s in [i * 0.04 for i in range(ROUND_SECONDS * 25 + 1)]
)
_DOT_FRAMES = " ".join(
    "{:.0f}% {{ transform: translate({}px, {}px); }}".format(s * 100 / ROUND_SECONDS, *_breath_point(s))
    for s in _STEPS
)

CSS = f"""
<style>
.mp-tip {{ background: #fff; border: 1.5px solid {BLUE}; }}
.mp-tip p {{ margin: 0; }}
.mp-tip-lead {{ padding: 1rem 1.25rem; border-bottom: 1px solid {BAND}; }}
.mp-tip-lead strong {{ display: block; font-size: 1.15rem; }}
.mp-tip-curve {{ padding: 1rem 1.25rem .5rem; border-bottom: 1px solid {BAND}; }}
.mp-tip img {{ display: block; }}
.mp-tip-curve div {{ position: relative; }}
.mp-tip-curve img {{ width: 100%; height: auto; }}
.mp-tip-curve b {{ position: absolute; transform: translate(-50%, -50%); font-size: 1.15rem; }}
.mp-tip-steps {{ display: flex; list-style: none; margin: 0 !important; padding: 0 !important; }}
.mp-tip-steps li {{ flex: 1; margin: 0 !important; padding: 1.1rem 1.25rem 1.25rem !important; }}
.mp-tip-steps li + li {{ border-left: 1px solid {BAND}; }}
.mp-tip-steps img {{ width: 120px; height: 96px; margin: 0 0 .75rem -12px; }}
.mp-tip-steps b {{ display: block; line-height: 1.3; margin-bottom: .2rem; }}
.mp-tip-steps span {{ color: {MUTED}; font-size: .95rem; line-height: 1.4; display: block; }}
@media (max-width: 640px) {{
  .mp-tip-steps {{ flex-direction: column; }}
  .mp-tip-steps li {{ display: flex; gap: 1rem; align-items: center; padding: .9rem 1rem !important; }}
  .mp-tip-steps li + li {{ border-left: 0; border-top: 1px solid {BAND}; }}
  .mp-tip-steps img {{ width: 90px; height: 72px; flex: none; margin: 0; }}
}}
</style>
"""


def _image(svg: str) -> str:
    return f'<img alt="" src="data:image/svg+xml,{quote(svg)}">'


def _svg(body: str) -> str:
    return _image(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 96" fill="none" stroke="{INK}" '
        f'stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )


def _dial(minutes: int) -> str:
    """A one-hour timer with the given minutes coloured in, to scale."""
    cx, cy, r = 60, 53, 36
    angle = minutes / 60 * 2 * pi
    ticks = "".join(
        f'<path d="M{cx + 30 * sin(a):.1f} {cy - 30 * cos(a):.1f}L{cx + r * sin(a):.1f} {cy - r * cos(a):.1f}"/>'
        for a in (i * pi / 6 for i in range(12))
    )
    return _svg(
        f'<path d="M60 17V8M52 8h16"/><circle cx="{cx}" cy="{cy}" r="{r}" fill="{PAGE}"/>'
        f'<path d="M{cx} {cy}V{cy - r}A{r} {r} 0 0 1 {cx + r * sin(angle):.1f} {cy - r * cos(angle):.1f}Z" fill="{HIGHLIGHT}"/>'
        f'<g stroke-width="1.5">{ticks}</g>'
    )


WINDOW = _svg(
    f'<rect x="26" y="8" width="68" height="74" fill="{PAGE}"/>'
    f'<circle cx="60" cy="52" r="15" fill="{HIGHLIGHT}"/>'
    '<path d="M60 30v-6M44.4 36.4l-4.2-4.2M75.6 36.4l4.2-4.2M38 52h-5M82 52h5" />'
    f'<path d="M26 64c12-9 22-7 34 0s24 5 34-3v21H26z" fill="{BAND}"/>'
    '<path d="M18 88h84"/>'
)

GLASS = _svg(
    f'<path d="M37 12l7 74h32l7-74z" fill="#fff"/>'
    f'<path d="M39.8 41c7-5 13-5 20 0s13 5 20.4 0L76 86H44z" fill="{BAND}"/>'
    f'<path d="M37 12l7 74h32l7-74"/><path d="M37 12h46"/><path d="M51 56l1.8 18" stroke="#fff" stroke-width="4"/>'
)


def _list_drawing(picked: bool) -> str:
    """A note with three handwritten lines, the second one marked if picked."""
    lines = ["M50 28c5-4 7 4 12 0s7 4 12 0 6 3 10 0", "M50 48c4-4 8 4 13 0s8 4 14 0",
             "M50 68c5-4 7 4 12 0s8 4 13 0 5 2 7 0"]
    body = '<path d="M28 8h54l12 12v68H28z" fill="#fff"/><path d="M82 8v12h12"/>'
    if picked:
        body += f'<path d="M33 48h54" stroke="{HIGHLIGHT}" stroke-width="15" stroke-linecap="butt"/>'
    for i, line in enumerate(lines):
        color = BAND if picked and i != 1 else INK
        body += f'<g stroke="{color}"><circle cx="40" cy="{28 + 20 * i}" r="2" fill="{color}"/><path d="{line}"/></g>'
    return _svg(body)


BED = _svg(
    f'<path d="M78 8a16 16 0 1 0 15 21A13 13 0 0 1 78 8z" fill="{HIGHLIGHT}"/>'
    f'<path d="M14 40v46M14 76h92M106 86V66"/>'
    f'<rect x="20" y="52" width="24" height="12" rx="5" fill="#fff"/>'
    f'<path d="M14 76V64h34c6-10 50-10 58 2v10z" fill="{BAND}"/>'
)

WEEK = _svg(
    '<rect x="14" y="16" width="92" height="66" fill="#fff"/><path d="M14 34h92M34 10v12M86 10v12"/>'
    + "".join(
        f'<rect x="{22 + 20 * (i % 4)}" y="{41 + 19 * (i // 4)}" width="14" height="13" '
        f'fill="{HIGHLIGHT if i == 7 else BLUE if i == 0 else PAGE}" stroke-width="1.5"/>'
        for i in range(8)
    )
)


def _breathing() -> str:
    width, height = 640, 185
    curve = _image(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">'
        f"<style>.dot {{ animation: breathe {ROUND_SECONDS}s linear infinite }}"
        f"@keyframes breathe {{ {_DOT_FRAMES} }}"
        "@media (prefers-reduced-motion: reduce) { .dot { display: none } }</style>"
        f'<polygon points="20,165 {_BREATH_LINE} 620,165" fill="{PAGE}"/>'
        f'<path d="M20 165H620" stroke="{BAND}" stroke-width="2"/>'
        f'<polyline points="{_BREATH_LINE}" fill="none" stroke="{BLUE}" stroke-width="5" '
        'stroke-linejoin="round" stroke-linecap="round"/>'
        f'<circle class="dot" r="13" fill="{HIGHLIGHT}" stroke="{INK}" stroke-width="4"/></svg>'
    )
    numbers = "".join(
        f'<b style="left:{x / width:.1%};top:{y / height:.1%}">{n}</b>'
        for n, x, y in ((1, 50, 85), (2, 168, 42), (3, 445, 75))
    )
    return f'<div class="mp-tip-curve" aria-hidden="true"><div>{curve}{numbers}</div></div>'


def _steps(steps: List[Tuple[str, str, str]], ordered: bool) -> str:
    tag = "ol" if ordered else "ul"
    items = "".join(f"<li>{art}<p><b>{title}</b><span>{text}</span></p></li>" for art, title, text in steps)
    return f'<{tag} class="mp-tip-steps">{items}</{tag}>'


def _tip(title: str, lead: str, body: str) -> str:
    return f'<div class="mp-tip"><p class="mp-tip-lead"><strong>{title}</strong>{lead}</p>{body}</div>'


TIPS = {
    "Depression": _tip(
        "Pick one small thing",
        "When energy is low, small is enough. Any one of these counts.",
        _steps([
            (WINDOW, "Get some daylight", "Step outside for five minutes."),
            (GLASS, "Drink a glass of water", "Just the one."),
            (_dial(2), "Do a two-minute task", "The yellow sliver is two minutes of an hour."),
        ], ordered=False),
    ),
    "Anxiety": _tip(
        "Breathe along for one minute",
        "Follow the curve. Six rounds take about a minute.",
        _breathing() + _steps([
            ("", "1. Breathe in", "Through your nose."),
            ("", "2. Breathe in again", "A short one on top."),
            ("", "3. Breathe out slowly", "Through your mouth, until your lungs feel empty."),
        ], ordered=True),
    ),
    "Stress": _tip(
        "Put it on paper",
        "Too many things at once is tiring. Get them out of your head first.",
        _steps([
            (_list_drawing(False), "1. Write down three things", "Whatever is asking for your attention today."),
            (_list_drawing(True), "2. Pick one to start with", "The other two can wait."),
            (_dial(10), "3. Take ten minutes off", "No screens. It's only this much of an hour."),
        ], ordered=True),
    ),
    "Balanced": _tip(
        "Keep doing what works",
        "All three scores are in the normal range.",
        _steps([
            (BED, "Keep your sleep steady", "Same bedtime, same wake-up time."),
            (WEEK, "Check in again in a week", "It's easier to spot a change early."),
        ], ordered=False),
    ),
}


def show_tip(focus: str) -> None:
    """Shows the activity for the result's primary focus."""
    st.html(CSS)
    st.html(TIPS[focus])
