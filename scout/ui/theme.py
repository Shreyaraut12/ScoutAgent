"""
Visual identity and the few HTML components. Everything dynamic goes through
`esc`, because posting text, employer names and answers are untrusted.
"""

from __future__ import annotations

from typing import Optional

import streamlit as st

# Characters that HTML or Markdown would act on, as entities (one pass).
_INERT = {ord(c): f"&#{ord(c)};" for c in "&<>\"'[]()*_`$~\\|#!:"}


def esc(text: object) -> str:
    return " ".join(str(text).split()).translate(_INERT)


def html_attr(value: str) -> str:
    """A URL already checked to be http(s), made safe inside a quoted attribute."""
    return value.translate({ord(c): f"&#{ord(c)};" for c in "&<>\"'"})


def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


CSS = """
<style>
:root{--ink:#0a0c11;--panel:rgba(255,255,255,.028);--line:rgba(255,255,255,.085);
--text:#e9ecf3;--muted:#98a1b3;--accent:#2dd4bf;--accent2:#8b7cf6;--warn:#f0b54a;
--serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;}
.stApp{background:
radial-gradient(900px 420px at 18% -8%,rgba(45,212,191,.13),transparent 62%),
radial-gradient(820px 460px at 86% -4%,rgba(139,124,246,.14),transparent 62%),var(--ink);}
header[data-testid="stHeader"],footer,#MainMenu,[data-testid="stDecoration"]{display:none;}
.block-container{max-width:1040px;padding:1.1rem 1.5rem 4rem;}
html{scroll-behavior:smooth;}
.brand{display:flex;align-items:center;gap:.65rem;font-weight:600;letter-spacing:.02em;}
.mark{width:26px;height:26px;border-radius:50%;position:relative;
background:conic-gradient(from 210deg,var(--accent),var(--accent2),transparent 78%,var(--accent));}
.mark:after{content:"";position:absolute;inset:5px;border-radius:50%;background:var(--ink);
box-shadow:inset 0 0 0 3px rgba(45,212,191,.55);}
.tag{display:inline-block;padding:.2rem .65rem;border-radius:99px;border:1px solid var(--line);
font-size:.74rem;color:var(--muted);letter-spacing:.04em;margin:0 .35rem .35rem 0;}
.hero{text-align:center;padding:1.8rem 0 1.2rem;}
.hero .mark{width:46px;height:46px;margin:0 auto .9rem;box-shadow:0 0 60px rgba(45,212,191,.35);}
.hero .mark:after{inset:9px;box-shadow:inset 0 0 0 5px rgba(45,212,191,.5);}
.hero h1{font-family:var(--serif);font-weight:500;font-size:2.45rem;margin:0;padding:0;letter-spacing:-.01em;}
.hero p{color:var(--muted);margin:.6rem auto 0;max-width:36rem;line-height:1.6;}
[data-testid="stChatInput"]{border:1px solid transparent;border-radius:18px;
background:linear-gradient(#10131b,#10131b) padding-box,
linear-gradient(120deg,rgba(45,212,191,.65),rgba(139,124,246,.55)) border-box;}
[data-testid="stChatInput"]{padding:.35rem .4rem;}
[data-testid="stChatInput"]>div{background:transparent;border:0;}
[data-testid="stChatInput"] textarea{min-height:3.4rem;font-size:1rem;}
[data-testid="stChatInputSubmitButton"]:not(:disabled){background:linear-gradient(120deg,#2dd4bf,#67c7e8);
color:#04110f;border-radius:10px;}
.stButton>button,.stDownloadButton>button{
border-radius:10px;border:1px solid var(--line);background:var(--panel);transition:border-color .15s;}
.stButton>button:hover,.stDownloadButton>button:hover{border-color:var(--accent);color:var(--text);}
.stButton>button:focus-visible,.stDownloadButton>button:focus-visible{outline:2px solid var(--accent);}
[class*="st-key-example_"] button{justify-content:flex-start;text-align:left;border-radius:14px;
padding:.85rem 1rem;min-height:6.4rem;height:100%;}
[class*="st-key-example_"] button div{justify-content:flex-start;white-space:normal;overflow:visible;}
[class*="st-key-example_"] button p{text-align:left;line-height:1.5;color:var(--muted);font-size:.86rem;
white-space:normal;overflow:visible;text-overflow:clip;}
[class*="st-key-example_"] button strong{color:var(--text);font-size:.98rem;font-weight:600;}
[class*="st-key-example_"] button [data-testid="stIconMaterial"]{color:var(--accent);font-size:1.4rem;
margin-right:.5rem;}
[class*="st-key-chip_"] button{border-radius:99px;font-size:.84rem;}
.flow{display:flex;flex-wrap:wrap;gap:.4rem;justify-content:center;list-style:none;padding:0;
margin:.5rem 0 1.1rem;}
.flow li{display:flex;align-items:center;gap:.4rem;margin:0;padding:.22rem .7rem;border-radius:99px;
border:1px solid var(--line);font-size:.78rem;color:var(--muted);}
.flow li i{width:7px;height:7px;border-radius:50%;border:1px solid var(--muted);display:inline-block;}
.flow li[data-state="done"]{color:var(--text);} .flow li[data-state="done"] i{background:var(--accent);border-color:var(--accent);}
.flow li[data-state="active"]{color:var(--text);border-color:var(--accent);}
.flow li[data-state="active"] i{background:var(--accent);border-color:var(--accent);box-shadow:0 0 0 3px rgba(45,212,191,.25);}
.flow li[data-state="waiting"]{color:var(--text);border-color:var(--warn);}
.flow li[data-state="waiting"] i{background:var(--warn);border-color:var(--warn);}
.flow li[data-state="skipped"]{border-style:dashed;} .flow li[data-state="skipped"] span{text-decoration:line-through;}
.flow small{color:var(--muted);font-size:.72rem;}
.meter{height:5px;background:rgba(255,255,255,.07);border-radius:3px;margin:.7rem 0 .3rem;}
.meter span{display:block;height:5px;border-radius:3px;background:var(--accent2);}
[data-testid="stElementContainer"]:has(.jump){position:sticky;top:0;z-index:20;}
.jump{display:flex;flex-wrap:wrap;gap:.4rem;padding:.6rem 0;background:rgba(10,12,17,.95);
border-bottom:1px solid var(--line);}
.jump a{font-size:.83rem;padding:.25rem .75rem;border-radius:99px;border:1px solid var(--line);
color:var(--muted)!important;text-decoration:none!important;}
.jump a:hover,.jump a:focus-visible{color:var(--text)!important;border-color:var(--accent);}
.card{border:1px solid var(--line);background:var(--panel);border-radius:14px;padding:1.05rem 1.15rem;}
.muted{color:var(--muted);font-size:.87rem;line-height:1.55;}
.bubble{max-width:78%;padding:.75rem 1rem;border-radius:14px;margin:.45rem 0;line-height:1.55;}
.bubble small{display:block;color:var(--muted);font-size:.7rem;letter-spacing:.09em;
text-transform:uppercase;margin-bottom:.2rem;}
.bubble.agent{border:1px solid var(--line);background:var(--panel);}
.bubble.you{margin-left:auto;background:rgba(139,124,246,.16);border:1px solid rgba(139,124,246,.3);}
.title{font-family:var(--serif);font-size:2rem;margin:.4rem 0 .5rem;line-height:1.25;}
.grid{display:grid;gap:.85rem;margin:1.1rem 0;}
.grid.four{grid-template-columns:repeat(4,minmax(0,1fr));}
@media (max-width:860px){.grid.four{grid-template-columns:repeat(2,minmax(0,1fr));}}
@media (max-width:480px){.grid.four{grid-template-columns:minmax(0,1fr);}}
.grid.two{grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));}
.metric .label{color:var(--muted);font-size:.74rem;letter-spacing:.08em;text-transform:uppercase;}
.metric{display:flex;flex-direction:column;align-items:flex-start;}
.metric .value{font-size:1.45rem;font-weight:600;margin:.35rem 0 .1rem;}
.metric .unit{color:var(--muted);font-size:.8rem;margin-bottom:.25rem;}
.metric .pill{margin-top:auto;}
.metric .muted{margin-bottom:.5rem;}
.pill{display:inline-flex;align-items:center;gap:.4rem;font-size:.73rem;color:var(--muted);
border:1px solid var(--line);border-radius:99px;padding:.1rem .55rem;margin-top:.45rem;}
.pill i{width:6px;height:6px;border-radius:50%;display:inline-block;}
.callout{border:1px solid rgba(240,181,74,.35);background:rgba(240,181,74,.07);border-radius:12px;
padding:.7rem 1rem;margin:.55rem 0;line-height:1.55;} .callout b{color:var(--warn);font-weight:600;}
.bar{display:grid;grid-template-columns:minmax(110px,38%) 1fr auto;gap:.75rem;align-items:center;
margin:.55rem 0;font-size:.88rem;}
.bar .name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.bar .track{height:8px;background:rgba(255,255,255,.055);border-radius:4px;}
.bar .fill{height:8px;min-width:3px;border-radius:0 4px 4px 0;background:#2bb8a6;}
.bar:hover .fill{background:var(--accent);} .bar .count{color:var(--muted);font-variant-numeric:tabular-nums;}
h2.section{font-family:var(--serif);font-weight:500;font-size:1.45rem;border-top:1px solid var(--line);
padding:1.2rem 0 .3rem;margin:.9rem 0 0;scroll-margin-top:3.6rem;}
.lead{font-size:1.05rem;line-height:1.75;max-width:70ch;} .item{margin:.9rem 0 .2rem;line-height:1.6;max-width:75ch;}
ul.notes li{color:var(--muted);font-size:.87rem;line-height:1.6;margin-bottom:.25rem;}
.credit{text-align:center;color:var(--muted);font-size:.82rem;margin-top:2.5rem;}
.adzuna-label{display:inline-block;min-width:116px;min-height:23px;line-height:23px;
text-align:center;border:1px solid var(--line);border-radius:4px;font-size:.85rem;}
</style>
"""

_CONFIDENCE = {"High": "#2dd4bf", "Medium": "#f0b54a", "Low": "#e27d60"}


ADZUNA_URL = "https://www.adzuna.co.uk/"


def attribution() -> None:
    """Required by the Adzuna API terms wherever its data is published."""
    html(f'<p class="credit">Salary and vacancy data: <a href="{ADZUNA_URL}" target="_blank" '
         'rel="noopener noreferrer">The Adzuna API</a></p>')


def inject() -> None:
    html(CSS.replace("\n\n", "\n"))


def pill(confidence: Optional[str]) -> str:
    if not confidence:
        return ""
    return (f'<span class="pill"><i style="background:{_CONFIDENCE.get(confidence, "#98a1b3")}">'
            f"</i>{esc(confidence)} confidence</span>")


def brand() -> str:
    return '<div class="brand"><div class="mark"></div>ScoutAgent</div>'


def hero(subtitle: str) -> None:
    html('<div class="hero"><div class="mark"></div><h1>Who are you hiring?</h1>'
         f"<p>{esc(subtitle)}</p></div>")


def bubble(who: str, text: str) -> None:
    name = "You" if who == "you" else "ScoutAgent"
    html(f'<div class="bubble {"you" if who == "you" else "agent"}"><small>{name}</small>{esc(text)}</div>')


def section(anchor: str, title: str) -> None:
    html(f'<h2 class="section" id="{anchor}">{esc(title)}</h2>')


def workflow(progress, into=None) -> None:
    """The five-step indicator. `into` is a placeholder updated while running."""
    words = {"done": "completed", "active": "in progress", "waiting": "waiting",
             "skipped": "skipped", "pending": "not started"}
    steps = "".join(
        f'<li data-stage="{s.key}" data-state="{s.state}" aria-label="{s.label}, {words[s.state]}">'
        f"<i></i><span>{s.label}</span>{f'<small>{esc(s.note)}</small>' if s.note else ''}</li>"
        for s in progress.stages())
    (into or st).markdown(f'<ol class="flow">{steps}</ol>', unsafe_allow_html=True)


def callout(title: str, detail: str) -> None:
    html(f'<div class="callout"><b>{esc(title)}.</b> {esc(detail)}</div>')


def metric_cards(metrics) -> str:
    cards = "".join(
        f'<div class="card metric"><div class="label">{esc(m.label)}</div>'
        f'<div class="value">{esc(m.value)}</div>'
        f'{f"<div class=unit>{esc(m.unit)}</div>" if m.unit else ""}'
        f'<div class="muted">{esc(m.detail)}</div>{pill(m.confidence)}</div>' for m in metrics)
    return f'<div class="grid four">{cards}</div>'


def bar_card(title: str, bars, note: str = "") -> str:
    """One series, so one hue and no legend. Each bar is labelled with its count
    and share, and its length is that share."""
    rows = "".join(
        f'<div class="bar" title="{esc(b.name)}&#58; {b.count} of {b.total} postings">'
        f'<div class="name">{esc(b.name)}</div><div class="track">'
        f'<div class="fill" style="width:{100 * b.count / max(b.total, 1):.1f}%"></div></div>'
        f'<div class="count">{b.count} of {b.total} · {round(100 * b.count / max(b.total, 1))}%</div>'
        f"</div>" for b in bars)
    return f'<div class="card"><b>{esc(title)}</b>{rows}{note}</div>'
