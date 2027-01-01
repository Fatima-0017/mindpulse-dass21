"""Presentation helpers for MindPulse: page styles, score scales and the history chart.

The look borrows from a printed questionnaire: pale form-blue page, ballpoint-blue
ink, and highlighter yellow that always means "this is where you are".
"""
import re
from html import escape
from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from core_engine import get_severity

SUBSCALES = ("Depression", "Anxiety", "Stress")
MAX_SCORE = 42

INK = "#16243B"
MUTED = "#4A5C76"
BLUE = "#1D4787"
PAGE = "#E8EFF6"
BAND = "#C3D1E1"
HIGHLIGHT = "#FFD84D"

CSS = f"""
<style>
.block-container {{ max-width: 43rem; padding-top: 2.25rem; padding-bottom: 4rem; }}
header[data-testid="stHeader"] {{ background: transparent; }}
h1, h2, h3 {{ text-wrap: balance; letter-spacing: -0.01em; }}
h1 {{ font-size: 2.3rem !important; font-weight: 700 !important; line-height: 1.15 !important; }}
h2 {{ font-size: 1.4rem !important; font-weight: 700 !important; }}

.mp-name {{ font-weight: 700; color: {BLUE}; margin: 0; }}
.mp-muted {{ color: {MUTED}; margin: 0; }}

/* Buttons: comfortable touch targets */
.stButton button, .stFormSubmitButton button, .stPopover button {{ min-height: 3rem; }}
.stButton button p, .stFormSubmitButton button p {{ font-weight: 600; }}

/* One box per question */
.mp-boxes {{ display: grid; grid-template-columns: repeat(21, 1fr); gap: 3px; margin: .25rem 0 1rem; }}
.mp-boxes span {{ height: 12px; border: 1.5px solid {BLUE}; background: #fff; }}
.mp-boxes .done {{ background: {BLUE}; }}
.mp-boxes .here {{ background: {HIGHLIGHT}; }}

/* Keep the answers in one place while question length changes */
.st-key-question {{ min-height: 7.5rem; justify-content: flex-end; padding-bottom: .5rem; }}
.st-key-question h1 {{ font-size: 1.75rem !important; line-height: 1.3 !important; padding: 0; }}

/* Answers: full-width rows */
.st-key-answers [role="radiogroup"] {{ gap: 0; width: 100%; border: 1.5px solid {BLUE}; background: #fff; }}
.st-key-answers .stRadio, .st-key-answers [role="radiogroup"] > div {{ width: 100%; }}
.st-key-answers [role="radiogroup"] > div + div {{ border-top: 1px solid {BAND}; }}
.st-key-answers [role="radiogroup"] label {{
  width: 100%; margin: 0; padding: .95rem 1rem; align-items: center; cursor: pointer;
}}
/* Long answers wrap in line with their text, not under the number */
.st-key-answers [role="radiogroup"] p {{ padding-left: 1.7rem; text-indent: -1.7rem; }}
.st-key-answers [role="radiogroup"] strong {{ display: inline-block; width: 1.43rem; text-indent: 0; }}
.st-key-answers [role="radiogroup"] label:hover {{ background: #F3F7FB; }}
.st-key-answers [role="radiogroup"] label:has(input:checked) {{ background: {HIGHLIGHT}; }}
.st-key-answers [role="radiogroup"] label:has(input:focus-visible) {{ outline: 3px solid {INK}; outline-offset: -3px; }}

[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{ color: {MUTED} !important; opacity: 1 !important; }}
.stButton button[kind="tertiary"] p {{ color: {BLUE}; text-decoration: underline; text-underline-offset: 3px; }}

/* Support details */
.st-key-support {{ background: #fff; border-left: 6px solid {BLUE}; padding: 1.25rem 1.5rem; margin-bottom: 1.25rem; }}
.mp-help {{ margin: 0 !important; padding: 0 !important; list-style: none; }}
.mp-help li {{ margin: 0 !important; padding: .55rem 0 !important; border-top: 1px solid {BAND}; }}
.mp-help a {{ color: {BLUE}; font-weight: 700; white-space: nowrap; text-underline-offset: 3px; }}

/* Score scales */
.mp-scale {{ margin: 0 0 1.9rem; }}
.mp-scale-head {{ display: flex; justify-content: space-between; align-items: baseline; gap: 1rem; margin-bottom: 1.1rem; }}
.mp-scale-head strong {{ font-size: 1.15rem; }}
.mp-scale-head .level {{ font-weight: 600; }}
.mp-track {{ position: relative; height: 18px; }}
.mp-seg {{ position: absolute; top: 0; height: 100%; background: {BAND}; border-right: 2px solid {PAGE}; box-sizing: border-box; }}
.mp-seg.here {{ background: {HIGHLIGHT}; }}
.mp-now {{ position: absolute; top: -7px; height: 32px; width: 4px; margin-left: -2px; background: {INK}; }}
.mp-before {{ position: absolute; top: 2px; height: 14px; width: 14px; margin-left: -7px; box-sizing: border-box;
  border: 2.5px solid {INK}; border-radius: 50%; background: {PAGE}; }}
.mp-ticks {{ position: relative; height: 1.3rem; margin-top: .5rem; font-size: .82rem; color: {MUTED}; font-variant-numeric: tabular-nums; }}
.mp-ticks span {{ position: absolute; transform: translateX(-50%); }}
.mp-ticks span:first-child {{ transform: none; }}
.mp-ticks span:last-child {{ transform: translateX(-100%); }}
.mp-key {{ display: flex; flex-wrap: wrap; gap: .25rem 1.5rem; color: {MUTED}; font-size: .92rem; margin: 0 0 1.5rem; }}
.mp-key i {{ display: inline-block; vertical-align: -2px; margin-right: .45rem; }}
.mp-key .k-now {{ width: 4px; height: 16px; background: {INK}; }}
.mp-key .k-before {{ width: 13px; height: 13px; border: 2.5px solid {INK}; border-radius: 50%; box-sizing: border-box; }}
.mp-key .k-here {{ width: 22px; height: 13px; background: {HIGHLIGHT}; }}

@media (max-width: 640px) {{
  .block-container {{ padding-top: 1.25rem; }}
  h1 {{ font-size: 1.85rem !important; }}
  .st-key-question {{ min-height: 8rem; }}
  .st-key-nav [data-testid="stHorizontalBlock"] {{ flex-wrap: nowrap; }}
  .st-key-nav [data-testid="stColumn"] {{ min-width: 0; }}
  .st-key-question h1 {{ font-size: 1.4rem !important; }}
  .mp-boxes {{ gap: 2px; }}
}}
</style>
"""


def apply_styles() -> None:
    st.html(CSS)


def helpline_list(helplines: List[str]) -> None:
    """Lists helplines with phone numbers that can be tapped to call."""
    items = ""
    for line in helplines:
        text = re.sub(
            r"\b(0[\d-]{8,}\d|1122)\b",
            lambda m: f'<a href="tel:{m[0].replace("-", "")}">{m[0]}</a>',
            escape(line),
        )
        text = text.replace(
            "findahelpline.com",
            '<a href="https://findahelpline.com" target="_blank" rel="noopener">findahelpline.com</a>',
        )
        items += f"<li>{text}</li>"
    st.html(f'<ul class="mp-help">{items}</ul>')


def question_boxes(current: int, answers: List[Optional[int]]) -> None:
    """Draws one small box per question: answered, current, or still to come."""
    boxes = "".join(
        f'<span class="{"here" if i == current else "done" if a is not None else ""}"></span>'
        for i, a in enumerate(answers)
    )
    st.html(f'<div class="mp-boxes" aria-hidden="true">{boxes}</div>')


def severity_bands(subscale: str) -> List[Dict]:
    """Start and end score of each severity level, read from the scoring rules."""
    bands: List[Dict] = []
    for score in range(MAX_SCORE + 1):
        label = get_severity(subscale, score)
        if not bands or bands[-1]["label"] != label:
            bands.append({"label": label, "start": score, "end": score})
        bands[-1]["end"] = score
    return bands


def _pct(score: float) -> float:
    return round(score / MAX_SCORE * 100, 2)


def score_scales(
    scores: Dict[str, int], severities: Dict[str, str], previous: Optional[Dict[str, int]] = None
) -> None:
    """Shows each score on its own 0-42 scale, with the official severity cut-offs."""
    key = '<span><i class="k-now"></i>This check-in</span>'
    if previous:
        key += '<span><i class="k-before"></i>Last check-in</span>'
    key += '<span><i class="k-here"></i>Your range</span>'
    html = f'<div class="mp-key">{key}</div>'

    for sub in SUBSCALES:
        score, level = scores[sub], severities[sub]
        bands = severity_bands(sub)
        segments, ticks = "", ""
        for i, band in enumerate(bands):
            end = bands[i + 1]["start"] if i + 1 < len(bands) else MAX_SCORE
            here = " here" if band["label"] == level else ""
            segments += (
                f'<div class="mp-seg{here}" title="{band["label"]}: {band["start"]} to {band["end"]}" '
                f'style="left:{_pct(band["start"])}%;width:{_pct(end - band["start"])}%"></div>'
            )
            ticks += f'<span style="left:{_pct(band["start"])}%">{band["start"]}</span>'
        ticks += f'<span style="left:100%">{MAX_SCORE}</span>'
        before = (
            f'<div class="mp-before" style="left:{_pct(previous[sub])}%"></div>' if previous else ""
        )
        spoken = f"{sub}: {score} out of {MAX_SCORE}, {level}."
        if previous:
            spoken += f" Last check-in: {previous[sub]}."
        html += f"""
        <div class="mp-scale">
          <div class="mp-scale-head"><strong>{sub}</strong>
            <span><span class="level">{escape(level.capitalize())}</span>, {score} of {MAX_SCORE}</span></div>
          <div class="mp-track" role="img" aria-label="{escape(spoken)}">{segments}{before}
            <div class="mp-now" style="left:{_pct(score)}%"></div></div>
          <div class="mp-ticks" aria-hidden="true">{ticks}</div>
        </div>"""
    st.html(html)


def _check_in_ticks(dates: pd.Series) -> List[pd.Timestamp]:
    """First check-in of each day, skipping any too close to the last label to fit."""
    days = dates.groupby(dates.dt.date).min().sort_values()
    gap = (dates.max() - dates.min()) * 0.15
    ticks: List[pd.Timestamp] = []
    for day in days:
        if not ticks or day - ticks[-1] >= gap:
            ticks.append(day)
    return ticks


def history_chart(history: List[Dict]) -> go.Figure:
    """One small line chart per subscale, because each has its own normal range."""
    df = pd.DataFrame(history)
    df["date"] = pd.to_datetime(df["date"])
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.11, subplot_titles=SUBSCALES
    )
    for row, sub in enumerate(SUBSCALES, start=1):
        normal_end = severity_bands(sub)[0]["end"]
        fig.add_hrect(
            y0=0, y1=normal_end, row=row, col=1, fillcolor="#D3DFEB", line_width=0, layer="below"
        )
        fig.add_trace(
            go.Scatter(
                x=df["date"], y=df[sub], mode="lines+markers", name=sub, cliponaxis=False,
                line=dict(color=BLUE, width=2),
                marker=dict(size=9, color=BLUE, line=dict(color=PAGE, width=2)),
                customdata=[get_severity(sub, s) for s in df[sub]],
                hovertemplate="%{x|%-d %b %Y}<br><b>%{y}</b>, %{customdata}<extra></extra>",
            ),
            row=row, col=1,
        )
        last = df.iloc[-1]
        fig.add_annotation(
            x=last["date"], y=last[sub], text=f"<b>{last[sub]}</b>", showarrow=False,
            xanchor="left", xshift=10, font=dict(color=INK), row=row, col=1,
        )
    # Subplot titles are the first three annotations; align them with the plot edge.
    for title in fig.layout.annotations[:3]:
        title.update(x=0, xanchor="left", font=dict(size=15, color=INK))
    fig.update_yaxes(range=[0, MAX_SCORE], tickvals=[0, 21, 42], gridcolor=BAND, zeroline=False, fixedrange=True)
    fig.update_xaxes(showgrid=False, tickformat="%-d %b", tickvals=_check_in_ticks(df["date"]), fixedrange=True)
    fig.update_layout(
        height=520, showlegend=False, margin=dict(l=8, r=36, t=32, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Atkinson Hyperlegible Next, sans-serif", size=14, color=MUTED),
        hoverlabel=dict(bgcolor="#FFFFFF", bordercolor=BLUE, font=dict(color=INK)),
    )
    return fig
