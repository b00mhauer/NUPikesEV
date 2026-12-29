"""Build the page — one HTML file that prices the season live in the browser.

Two builds from the same source:

The params and the tape are baked in, so it opens instantly and works off a disk
with no network. Served next to its data files it refetches them on load, so
every scheduled run reaches the phone; either way it then polls ESPN directly
(two calls: the league's matchup view and the pro schedule it caches) and
reprices 15,000 seasons in the browser between runs.

The page is open — no gate. Anyone with the link sees the league.

Usage: python scripts/build_app.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PARAMS = REPO / "data" / "params.json"
COMMISH = REPO / "data" / "commish_ranks.json"
TAPE = REPO / "data" / "ev_history.json"
THEME = REPO / "web" / "theme.css"
OUT = REPO / "_site" / "index.html"
SIMS = 15000


def load_tape(season: int) -> dict:
    empty = {"season": season, "at": [], "week": [], "recon": [], "series": {}}
    return json.loads(TAPE.read_text()) if TAPE.exists() else empty


def head(title: str, extra_css: str = "") -> str:
    """A complete head + opening body: the theme inlined (the page must be one
    file), then this page's own layout on top, tokens only."""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{title}</title>
<style>
{THEME.read_text()}

/* ---- page layout (token-based only; no raw hex) ---- */
{extra_css}
</style></head>
<body class="pt">"""

CSS = """
body{margin:0;background:var(--bg);}
.pt-root{min-height:100vh;}
.wrap{max-width:760px;margin:0 auto;padding:0 10px 56px;}
.topbar{position:sticky;top:0;z-index:20;display:flex;align-items:center;gap:10px;
  background:var(--surface-2);border-bottom:2px solid var(--grid-strong);
  margin:0 -10px 10px;padding:9px 12px;}
.brand{font-size:var(--fs-h2);letter-spacing:.14em;text-transform:uppercase;
  color:var(--text-secondary);font-weight:700;}
.brand b{color:var(--amber);}
.state{margin-left:auto;text-align:right;font-size:var(--fs-tiny);color:var(--text-muted);
  line-height:1.3;}
.state .now{color:var(--text-secondary);}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--grid-strong);
  margin-right:5px;vertical-align:middle;}
.dot.on{background:var(--down);animation:pulse 1.6s infinite;}
.dot.warn{background:var(--warning);}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
button{background:var(--surface-3);border:1px solid var(--grid-strong);color:var(--text-secondary);
  border-radius:var(--radius);padding:6px 10px;font-family:var(--font-mono);font-size:var(--fs-small);
  cursor:pointer;}
button:hover{border-color:var(--amber);color:var(--amber);}
button.busy{color:var(--amber);border-color:var(--amber);}
button.busy span{display:inline-block;animation:spin .8s linear infinite;}
@keyframes spin{to{transform:rotate(360deg);}}
section{margin-bottom:12px;}
.pt-panel>header{display:flex;align-items:baseline;gap:8px;}
.pt-panel>header .sub{margin-left:auto;font-size:var(--fs-tiny);color:var(--text-muted);
  letter-spacing:0;text-transform:none;}

/* --- hero --- */
.hero{padding:14px 14px 12px;}
.hero .who{font-size:var(--fs-tiny);letter-spacing:.16em;text-transform:uppercase;
  color:var(--text-muted);display:flex;align-items:center;gap:8px;}
.hero .who .nm{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.hero .money{font-size:var(--fs-mega);line-height:1;color:var(--amber);
  font-variant-numeric:tabular-nums;margin:2px 0 1px;}
.hero .money.neg{color:var(--down);}
.hero .swing{font-size:var(--fs-small);color:var(--text-secondary);}
.hero .pick{flex:0 0 auto;font-size:var(--fs-tiny);color:var(--text-muted);cursor:pointer;
  border:1px solid var(--grid-strong);border-radius:var(--radius);padding:2px 7px;
  letter-spacing:.06em;}
.hero .pick:hover{color:var(--amber);border-color:var(--amber);}
.stakes{margin-top:11px;border-top:1px solid var(--grid);padding-top:9px;}
.stakes .lab{font-size:var(--fs-tiny);color:var(--text-muted);text-transform:uppercase;
  letter-spacing:.08em;}
.stakes .two{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:5px;}
.stakes .side{background:var(--surface-2);border:var(--border);border-radius:var(--radius);
  padding:7px 9px;}
.stakes .side .k{font-size:var(--fs-tiny);color:var(--text-muted);text-transform:uppercase;}
.stakes .side .v{font-size:var(--fs-h2);font-variant-numeric:tabular-nums;}
.stakes .side .v.pos{color:var(--up);} .stakes .side .v.neg{color:var(--down);}
/* A win can still leave you under water and a loss can leave you well above it,
   so the sign of the number decides the colour. Exactly $0 stays neutral. */
.stakes .side small{display:block;color:var(--text-muted);font-size:var(--fs-tiny);}
.mu .swingline{grid-column:1/-1;text-align:center;font-size:var(--fs-tiny);color:var(--text-muted);
  padding-top:2px;}
.mu .book{grid-column:1/-1;display:flex;justify-content:center;gap:10px;flex-wrap:wrap;
  padding-top:3px;font-size:var(--fs-tiny);color:var(--text-muted);
  font-variant-numeric:tabular-nums;}
.mu .book b{color:var(--text-secondary);font-weight:400;}
.mu .book .ml{color:var(--text-primary);}
.book-note{padding:0 12px 10px;font-size:9px;color:var(--text-muted);text-align:center;}
.mu .swingline b{color:var(--amber);}
.mu .gname{grid-column:1/-1;text-align:center;font-size:var(--fs-small);color:var(--text-primary);
  text-transform:uppercase;letter-spacing:.08em;}
.mu .gname i{font-style:normal;color:var(--text-muted);text-transform:none;letter-spacing:0;}
/* --- the crawl: every team as a quote, bottom of the screen --- */
.ticker{position:fixed;left:0;right:0;bottom:0;height:34px;z-index:30;overflow:hidden;
  display:flex;align-items:center;background:var(--surface-2);
  border-top:2px solid var(--amber-dim);box-shadow:0 -6px 18px rgba(0,0,0,.45);}
.ticker .tag{flex:0 0 auto;align-self:stretch;display:flex;align-items:center;padding:0 10px;
  background:var(--amber);color:var(--amber-ink);font-size:var(--fs-tiny);font-weight:700;
  letter-spacing:.12em;text-transform:uppercase;z-index:2;}
.ticker .win{flex:1;overflow:hidden;}
.ticker .track{display:inline-flex;white-space:nowrap;will-change:transform;
  animation:crawl 80s linear infinite;}
.ticker .track:hover,.ticker.paused .track{animation-play-state:paused;}
.ticker .q{padding:0 15px;font-size:var(--fs-small);color:var(--text-muted);
  font-variant-numeric:tabular-nums;}
.ticker .q b{color:var(--text-primary);letter-spacing:.05em;}
.ticker .q .v{color:var(--text-secondary);}
.ticker .q .up{color:var(--up);} .ticker .q .dn{color:var(--down);}
.ticker .q.note b{color:var(--amber);}
@keyframes crawl{from{transform:translateX(0);}to{transform:translateX(-50%);}}
@media (prefers-reduced-motion: reduce){.ticker .track{animation:none;}}
.movers{padding:8px 12px 12px;font-size:var(--fs-small);}
.movers .m{display:flex;gap:8px;padding:3px 0;align-items:baseline;}
.movers .m .tm{width:58px;color:var(--text-secondary);}
.movers .m .d{font-variant-numeric:tabular-nums;font-weight:700;width:64px;}
.movers .m .why{color:var(--text-muted);font-size:var(--fs-tiny);}
.chips{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-top:11px;}
.chip{background:var(--surface-2);border:var(--border);border-radius:var(--radius);padding:7px 6px;
  text-align:center;}
.chip .k{font-size:var(--fs-tiny);color:var(--text-muted);text-transform:uppercase;
  letter-spacing:.06em;display:block;}
.chip .v{font-size:var(--fs-h2);color:var(--text-primary);font-variant-numeric:tabular-nums;}
.chip.bad .v{color:var(--down);}
.chip.good .v{color:var(--up);}

/* --- money table --- */
.pt-table td,.pt-table th{padding:5px 6px;}
.crows{table-layout:fixed;width:100%;border-collapse:collapse;}
.crows th{font-size:var(--fs-tiny);color:var(--text-muted);font-weight:400;padding:3px 0;}
.crows td{text-align:center;padding:3px 0;font-size:15px;line-height:1.5;}
.crows td.pl{width:2.1em;text-align:right;padding-right:5px;
  font-size:var(--fs-tiny);color:var(--text-muted);font-variant-numeric:tabular-nums;}
.crows th.pl{text-align:right;padding-right:5px;}
.crows tr:nth-child(even) td{background:color-mix(in srgb,var(--text-primary) 4%,transparent);}
.crows .mv{font-size:var(--fs-tiny);}
.chatcol{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:6px 0 8px;}
.chead{font-size:var(--fs-tiny);color:var(--up);letter-spacing:.08em;
  padding-bottom:4px;border-bottom:1px solid var(--grid);}
.chead.circus{color:var(--warning);}
.srow{display:flex;align-items:baseline;gap:6px;padding:3px 0;font-size:var(--fs-small);}
.srow .n{color:var(--text-muted);width:1.1em;}
.srow .wk{font-weight:700;font-variant-numeric:tabular-nums;width:1.9em;text-align:right;}
.srow .nm{color:var(--text-primary);flex:1;overflow:hidden;text-overflow:ellipsis;
  white-space:nowrap;}
.srow .yr{color:var(--text-muted);font-size:var(--fs-tiny);}
.srow.on .wk{color:var(--amber);}
.srow.us .nm{color:var(--amber);}
.srow .onnow{color:var(--amber);}
@media (max-width:360px){.chatcol{grid-template-columns:1fr;}}
.first{margin-top:6px;}
.first .frow{display:flex;align-items:baseline;gap:8px;padding:3px 2px;
  border-bottom:1px solid var(--grid);}
.first .frow:last-child{border-bottom:0;}
.first .frow.us .ab{color:var(--amber);}
.first .ab{width:3.4em;font-weight:600;}
.first .pc{width:3.6em;text-align:right;font-variant-numeric:tabular-nums;}
.first .seeking{color:var(--text-secondary);font-size:var(--fs-small);}
.first .held{color:var(--text-muted);font-size:var(--fs-small);}
.first .frow.nv .pc{color:var(--up);}
.bench td.rk{color:var(--text-muted);width:1.6em;text-align:right;}
.bench td.tm{font-weight:600;}
.bench tr.us td{background:color-mix(in srgb,var(--amber) 10%,transparent);}
.bench .sit{color:var(--warning);font-variant-numeric:tabular-nums;}
.bench .sit.none{color:var(--text-muted);}
.bench{table-layout:fixed;width:100%;}
.bench th.bw{text-align:left;}
.bench col.c-rk{width:2.1em;} .bench col.c-tm{width:4.1em;}
.bench col.c-dp{width:4.1em;} .bench col.c-st{width:2.6em;}
.bench .who{color:var(--text-secondary);font-size:var(--fs-small);
  display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.bench .who b{color:var(--text-primary);font-weight:600;}
.bench-note{color:var(--text-muted);font-size:var(--fs-tiny);padding:6px 2px 0;
  line-height:1.5;}
.agree,.bub{width:100%;height:auto;display:block;}
.agree .ref,.bub .ref{stroke:var(--grid);stroke-width:1;stroke-dasharray:3 3;}
.agree .gl,.bub .gl{stroke:var(--grid);stroke-width:.5;}
.agree .ax,.bub .ax{fill:var(--text-muted);font-size:7px;}
.agree .axl,.bub .axl{fill:var(--text-secondary);font-size:7.5px;}
.agree .em{font-size:12px;text-anchor:middle;dominant-baseline:central;
  cursor:default;}
.agree g:hover .em{font-size:14px;}
.agree-tbl{font-size:var(--fs-small);color:var(--text-secondary);}
.agree-tbl summary{cursor:pointer;color:var(--text-muted);
  font-size:var(--fs-tiny);padding:2px 0;}
.agree-tbl table{width:100%;border-collapse:collapse;margin-top:4px;}
.agree-tbl td,.agree-tbl th{padding:2px 4px;text-align:right;
  font-variant-numeric:tabular-nums;}
.agree-tbl th{color:var(--text-muted);font-weight:400;font-size:var(--fs-tiny);}
.agree-tbl td:first-child,.agree-tbl th:first-child{text-align:left;}
.bub .dot{stroke-width:1.2;fill-opacity:.26;cursor:default;}
.bub .dot.win{fill:var(--up);stroke:var(--up);}
.bub .dot.lose{fill:var(--down);stroke:var(--down);}
.bub .dot.even{fill:var(--text-muted);stroke:var(--text-muted);}
.bub g:hover .dot{fill-opacity:.5;}
.bub .tag{fill:var(--text-primary);font-size:5.4px;text-anchor:middle;
  dominant-baseline:central;cursor:default;font-weight:600;
  /* twelve teams inside a four-point cluster: a tag will land on somebody
     else's bubble no matter how it is nudged, so give every one a halo of the
     panel's own ground and let it read over whatever it crosses. */
  paint-order:stroke fill;stroke:var(--surface-1);stroke-width:1.7px;
  stroke-linejoin:round;}
.bub .em{text-anchor:middle;dominant-baseline:central;cursor:default;}
.odds{width:100%;height:auto;display:block;overflow:visible;}
.odds .gl{stroke:var(--grid);stroke-width:.5;}
.odds .ax{fill:var(--text-muted);font-size:6.5px;}
.odds .ol{fill:none;stroke:var(--text-secondary);stroke-width:1.2;opacity:.5;
  stroke-linejoin:round;stroke-linecap:round;}
.odds .ol.me{stroke:var(--amber);stroke-width:2;opacity:1;}
.odds g:hover .ol{stroke:var(--text-primary);opacity:1;}
.odds .oe{font-size:8px;dominant-baseline:central;cursor:default;}
.oddsnote{display:flex;flex-wrap:wrap;gap:4px 16px;padding:4px 2px 0;
  font-size:var(--fs-tiny);color:var(--text-muted);}
.pwtbl{width:100%;margin-top:10px;}
.pwtbl th{font-size:var(--fs-tiny);color:var(--text-muted);font-weight:400;
  text-align:left;padding:3px 5px;white-space:nowrap;}
.pwtbl th.pt-num,.pwtbl td.pt-num{text-align:right;}
.pwtbl td{padding:4px 5px;border-top:1px solid var(--grid);
  font-variant-numeric:tabular-nums;white-space:nowrap;}
.pwtbl .who b{color:var(--text-primary);font-weight:600;}
.pwtbl .who .e{margin-right:4px;}
.pwtbl .opp{color:var(--text-muted);font-size:var(--fs-tiny);}
.pwtbl .now{color:var(--text-primary);}
.pwtbl .win{color:var(--up);} .pwtbl .lose{color:var(--down);}
.pwtbl tr.me td{background:var(--surface-3);}
.pwtbl .pbar{width:40%;}
.pwtbl .trk{position:relative;display:block;height:10px;background:var(--surface-2);
  border:1px solid var(--grid);border-radius:var(--radius);}
.pwtbl .rng{position:absolute;top:0;bottom:0;background:var(--amber);opacity:.55;}
.pwtbl .pin{position:absolute;top:-2px;bottom:-2px;width:2px;
  background:var(--text-primary);}
.pwtbl .tag span{font-size:var(--fs-tiny);letter-spacing:.06em;padding:1px 5px;
  border-radius:var(--radius);border:1px solid var(--grid-strong);
  color:var(--text-secondary);}
.pwtbl .tag .in{color:var(--up);border-color:var(--up);}
.pwtbl .tag .out{color:var(--text-muted);}
.pwtbl .tag .win{color:var(--amber);border-color:var(--amber);}
.pwtbl .tag .help{color:var(--text-secondary);}
/* ---- the calculator ---- */
.calc .gms{display:grid;gap:6px;margin-bottom:10px;
 grid-template-columns:repeat(auto-fit,minmax(190px,1fr));}
.calc .gm{border:var(--border);border-radius:var(--radius);overflow:hidden;}
.calc .cs{display:block;padding:3px 6px 4px;
 background:var(--surface-2);border-bottom:1px solid var(--grid);}
.calc .gm .cs:last-child{border-bottom:0;}
.calc .cs.w{background:var(--surface-3);}
.calc .cs .top{display:flex;align-items:baseline;gap:6px;}
.calc .cs .who{flex:1;display:flex;align-items:center;gap:5px;min-width:0;cursor:pointer;
 color:var(--text-secondary);font-size:var(--fs-small);}
.calc .cs.w .who{color:var(--text-primary);}
.calc .cs.w .who b{color:var(--amber);}
.calc .cs .who b{font-weight:600;}
.calc .cs .val{font-size:var(--fs-small);color:var(--text-muted);
 font-variant-numeric:tabular-nums;}
.calc .cs.w .val{color:var(--text-primary);}
.calc .cs .val .dl{font-style:normal;margin-left:4px;color:var(--amber);
 font-size:var(--fs-tiny);}
.calc .cs input[type=range]{-webkit-appearance:none;appearance:none;display:block;
 width:100%;height:4px;border-radius:2px;margin:4px 0 0;cursor:pointer;}
.calc .cs input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;
 width:13px;height:13px;border-radius:50%;background:var(--text-secondary);}
.calc .cs.w input[type=range]::-webkit-slider-thumb{background:var(--amber);}
.calc .cs input[type=range]::-moz-range-thumb{width:13px;height:13px;border:0;
 border-radius:50%;background:var(--text-secondary);}
.calc .cs.w input[type=range]::-moz-range-thumb{background:var(--amber);}
.calc .cs input[type=range]:focus-visible{outline:1px solid var(--amber);outline-offset:3px;}
.calc .bar{display:flex;align-items:center;gap:10px;margin-bottom:8px;
 font-size:var(--fs-tiny);color:var(--text-muted);}
.calc .bar button{font:inherit;font-size:var(--fs-tiny);color:var(--text-secondary);
 background:var(--surface-2);border:var(--border);border-radius:var(--radius);
 padding:2px 8px;cursor:pointer;letter-spacing:.06em;text-transform:uppercase;}
.calc .bar button:hover{color:var(--amber);border-color:var(--amber);}
.calc .cut td{border-bottom:2px solid var(--amber);}
.calc .sd{color:var(--text-muted);width:1%;white-space:nowrap;}
.calc tr.in .ab{color:var(--up);} .calc tr.in .sd{color:var(--up);}
.calc tr.me td{background:var(--surface-3);}
.calc .rule{font-size:var(--fs-tiny);color:var(--text-muted);margin-bottom:4px;}
/* The whole point of this panel is reading it at a glance, which on a phone
   means not scrolling it. Two games per row and tighter rows bring it from
   ~900px to a single screen; nothing is dropped, it just stops sprawling. */
@media (max-width:520px){
 .calc .gms{grid-template-columns:1fr 1fr;gap:5px;margin-bottom:7px;}
 .calc .cs{padding:2px 5px 3px;}
 .calc .cs .who,.calc .cs .val{font-size:var(--fs-tiny);}
 .calc .cs input[type=range]{height:3px;margin-top:3px;}
 .calc .bar{margin-bottom:6px;}
 .calc .rule{margin-bottom:2px;}
 .calc td,.calc th{padding-top:2px;padding-bottom:2px;}
 .calc .note{margin-top:5px;padding-left:6px;}
}
.calc .note{margin-top:8px;font-size:var(--fs-tiny);color:var(--text-secondary);
 border-left:2px solid var(--amber);padding-left:8px;}
.calc .note b{color:var(--text-primary);}
.pwtbl .tag i{font-style:normal;}
.pwtbl .tag .sm{display:none;}
/* 400px of table in a 390px phone pushed the whole PAGE sideways -- the header
   and every panel below it scrolled with it. The tag column was the overflow,
   so on a narrow screen it loses its long wording and the bar gives up width. */
@media (max-width:520px){
 .pwtbl .opp,.pwtbl th:nth-child(2){display:none;}
 .pwtbl .tag .lg{display:none;} .pwtbl .tag .sm{display:inline;}
 .pwtbl .tag span{letter-spacing:.03em;padding:1px 3px;}
 .pwtbl .pbar{width:26%;}
 .pwtbl td,.pwtbl th{padding-left:3px;padding-right:3px;}
}
.cgtbl{width:100%;}
.cgtbl th{font-size:var(--fs-tiny);color:var(--text-muted);font-weight:400;
  text-align:left;padding:3px 6px;}
.cgtbl th.pt-num,.cgtbl td.pt-num{text-align:right;}
.cgtbl td{padding:4px 6px;border-top:1px solid var(--grid);
  font-variant-numeric:tabular-nums;}
.cgtbl .who{white-space:nowrap;}
.cgtbl .who .e{margin-right:5px;}
.cgtbl .who b{color:var(--text-primary);font-weight:600;}
.cgtbl .rec{color:var(--text-primary);white-space:nowrap;}
.cgtbl .none{color:var(--text-muted);font-size:var(--fs-tiny);}
.cgtbl .all{color:var(--text-muted);white-space:nowrap;}
.cgtbl .share{width:3.2em;}
.cg.win .share{color:var(--up);} .cg.lose .share{color:var(--down);}
.cgtbl .cgbar{width:42%;line-height:0;}
/* `cgbar`, not `bar`: the Shame plaque already owns `.bar` and its flex rules
   were landing on this table cell, which is what put an 8px hole in the middle
   of every 1-1 split and then collapsed the fills to nothing. Flex on the inner
   wrapper gives the 2px separator stacked fills want, and no inline gaps. */
.cgtbl .cgbar .bw{display:flex;align-items:center;gap:2px;}
.cgtbl .cgbar .bw span{height:9px;}
.cgtbl .cgbar .w{background:var(--up);}
.cgtbl .cgbar .l{background:var(--down);}
.cgtbl .cgbar .tt{background:var(--text-muted);}
@media (max-width:520px){.cgtbl .all,.cgtbl th:last-child{display:none;}}
.bub .zone{fill:var(--text-muted);font-size:6px;fill-opacity:.65;}
.bubkey{display:flex;flex-wrap:wrap;gap:4px 14px;padding:4px 2px 0;
  font-size:var(--fs-tiny);color:var(--text-muted);}
.bubkey i{display:inline-block;width:8px;height:8px;border-radius:50%;
  margin-right:4px;vertical-align:-1px;opacity:.8;}
.bubkey .w{background:var(--up);} .bubkey .l{background:var(--down);}
.bubkey .e{background:var(--text-muted);}
.gradegrid{table-layout:fixed;width:100%;}
.gradegrid th,.gradegrid td{padding:5px 2px;text-align:center;font-size:var(--fs-tiny);}
.gradegrid th.rk,.gradegrid td.rk{width:1.6em;color:var(--text-muted);}
.gradegrid th.tm,.gradegrid td.tm{width:3.4em;text-align:left;color:var(--text-secondary);
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.gradegrid td{font-variant-numeric:tabular-nums;}
.gradegrid td.ov,.gradegrid th.ov{font-weight:600;
  border-left:1px solid var(--border);color:var(--text-primary);}
.gradegrid td.gA{color:var(--up);}
.gradegrid td.gB{color:var(--text-primary);}
.gradegrid td.gC{color:var(--text-secondary);}
.gradegrid td.gD{color:var(--warning);}
.gradegrid td.gF{color:var(--down);}
.pt-table tr.us td{background:color-mix(in srgb,var(--amber) 11%,transparent);}
.pt-table tr.us td:first-child{box-shadow:inset 3px 0 0 var(--amber);}
.pt-table tr.row{cursor:pointer;}
.tm{font-weight:700;color:var(--text-primary);}
.hurt{color:var(--down);font-size:var(--fs-tiny);}
.own{color:var(--text-muted);font-size:var(--fs-tiny);display:block;}
.ev{font-variant-numeric:tabular-nums;font-weight:700;}
.ev.pos{color:var(--up);} .ev.neg{color:var(--down);}
.d24{font-size:var(--fs-tiny);color:var(--text-muted);text-transform:uppercase;
     letter-spacing:.04em;margin:2px 0 5px;}
.d24 b{font-variant-numeric:tabular-nums;color:var(--text-primary);letter-spacing:0;}
.d24 b.pos{color:var(--up);} .d24 b.neg{color:var(--down);}
.gr{font-weight:700;font-variant-numeric:tabular-nums;}
.ga{color:var(--up);} .gb{color:var(--series-1);} .gc{color:var(--text-secondary);}
.gd{color:var(--amber);} .gf{color:var(--down);}
.rng{display:flex;gap:4px;margin:0 0 4px;}
.rb{background:var(--surface-2);border:var(--border);border-radius:var(--radius);
    color:var(--text-muted);font:inherit;font-size:var(--fs-tiny);letter-spacing:.04em;
    padding:2px 8px;cursor:pointer;}
.rb.on{color:var(--amber);border-color:var(--amber);}
.rb.off{opacity:.35;cursor:default;}
.detail td{background:var(--surface-2);white-space:normal;}
.dist{display:flex;align-items:flex-end;gap:2px;height:44px;margin:6px 0 4px;}
.dist i{flex:1;background:var(--grid-strong);border-radius:1px 1px 0 0;min-height:1px;
  position:relative;}
.dist i.p1{background:var(--up);} .dist i.p2{background:var(--series-1);}
.dist i.p3{background:var(--series-3);} .dist i.p12{background:var(--down);}
.dist-ax{display:flex;gap:2px;font-size:var(--fs-tiny);color:var(--text-muted);}
.dist-ax span{flex:1;text-align:center;}
.facts{display:grid;grid-template-columns:repeat(2,1fr);gap:3px 12px;font-size:var(--fs-tiny);
  color:var(--text-secondary);margin-top:6px;}
.facts b{color:var(--text-primary);font-variant-numeric:tabular-nums;}

/* --- shame + week --- */
.bars{padding:8px 12px 12px;}
.bar{display:flex;align-items:center;gap:8px;margin:5px 0;font-size:var(--fs-small);}
.bar .lab{width:58px;color:var(--text-secondary);}
.bar .track{flex:1;height:13px;background:var(--surface-3);border-radius:var(--radius);overflow:hidden;}
.bar .fill{display:block;height:100%;background:var(--down);min-width:2px;}
.bar .pct{width:46px;text-align:right;font-variant-numeric:tabular-nums;color:var(--text-primary);}
.mu{padding:4px 12px 12px;}
.mu .m{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:8px;
  padding:7px 0;border-bottom:1px solid var(--grid);font-size:var(--fs-small);}
.mu .m:last-child{border-bottom:none;}
.mu .side{display:flex;flex-direction:column;}
.mu .side.r{text-align:right;}
.mu .side small{color:var(--text-muted);font-size:var(--fs-tiny);}
.mu .win{color:var(--up);} .mu .lose{color:var(--text-muted);}
.mu .odds{font-variant-numeric:tabular-nums;color:var(--text-secondary);font-size:var(--fs-tiny);
  text-align:center;min-width:74px;}
details.pt-panel{padding:0;}
details summary{padding:7px 12px;cursor:pointer;color:var(--amber);font-size:var(--fs-tiny);
  letter-spacing:.1em;text-transform:uppercase;list-style:none;}
details summary::-webkit-details-marker{display:none;}
details summary::after{content:" +";}
details[open] summary::after{content:" \\2212";}
.note{padding:0 12px 12px;font-size:var(--fs-small);color:var(--text-secondary);line-height:1.5;}
.note b{color:var(--text-primary);} .note code{color:var(--amber);font-size:var(--fs-tiny);}
.note ul{margin:6px 0;padding-left:18px;} .note li{margin:3px 0;}
/* --- the tape --- */
.chart{width:100%;height:auto;max-height:150px;overflow:visible;margin:4px 0 2px;}
.chart .ln{fill:none;stroke:var(--amber);stroke-width:2;}
.chart .ln.recon{stroke-dasharray:3 3;opacity:.55;}
.chart .zero{stroke:var(--grid-strong);stroke-width:1;stroke-dasharray:3 3;}
.chart .gl{stroke:var(--grid);stroke-width:1;}
.chart text{fill:var(--text-muted);font-size:9px;font-family:var(--font-mono);}
.chart .area{fill:var(--amber);opacity:.10;}
.inj{margin-top:7px;font-size:var(--fs-tiny);color:var(--text-secondary);}
.inj b{color:var(--down);} .inj .row{display:flex;gap:6px;padding:1px 0;}
.inj .row span:last-child{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--text-muted);}
.lineup{margin-top:7px;font-size:var(--fs-tiny);color:var(--text-muted);
  display:grid;grid-template-columns:repeat(3,1fr);gap:1px 8px;}
.lineup b{color:var(--text-secondary);font-weight:400;}
@media(max-width:430px){
  .topbar{margin-left:-7px;margin-right:-7px;}   /* must match the wrap's padding */
  .lineup{grid-template-columns:repeat(2,1fr);}
  .wrap{padding:0 7px 48px;}
  .hide-s{display:none;}
  .chips{grid-template-columns:repeat(2,1fr);}
}
"""

BODY = """
<div class="wrap">
 <div class="topbar">
  <div class="brand">PIKE <b>EV</b></div>
  <div class="state"><span class="now"><span class="dot" id="dot"></span><span id="phase">loading</span></span><br><span id="stamp"></span></div>
  <button id="refresh" title="refresh now"><span>↻</span></button>
 </div>

 <section class="pt-panel hero" id="hero"></section>

 <section class="pt-panel" id="moneypanel">
  <header>The money<span class="sub" id="moneysub"></span></header>
  <table class="pt-table"><thead><tr>
    <th>Team</th><th class="pt-num">EV</th><th class="pt-num">Playoff</th>
    <th class="pt-num hide-s">Money</th><th class="pt-num">Champ</th><th class="pt-num">Plaque</th>
  </tr></thead><tbody id="money"></tbody></table>
 </section>

 <section class="pt-panel" id="moverspanel" hidden>
  <header>Movers<span class="sub" id="moversub">last 24 hours</span></header>
  <div class="movers" id="movers"></div>
 </section>

 <section class="pt-panel">
  <header>Shame plaque<span class="sub">worst regular-season record</span></header>
  <div class="bars" id="shame"></div>
 </section>

 <section class="pt-panel" id="weekpanel">
  <header><span id="wklabel">Week</span> <span id="wknum"></span><span class="sub" id="wksub"></span></header>
  <div class="mu" id="week"></div>
  <div class="book-note" id="booknote"></div>
 </section>

 <section class="pt-panel">
  <header>Lineup grades<span class="sub">the full-strength nine, graded by position</span></header>
  <div id="gradegrid"></div>
 </section>

 <section class="pt-panel" id="benchpanel" hidden>
  <header>Benchwarmer rankings<span class="sub" id="benchsub"></span></header>
  <table class="pt-table bench">
   <colgroup><col class="c-rk"><col class="c-tm"><col class="c-dp"><col class="c-st"><col></colgroup>
   <thead><tr>
    <th class="rk"></th><th class="tm">Team</th>
    <th class="pt-num">Depth</th><th class="pt-num">Sit</th>
    <th class="bw">Best</th>
  </tr></thead><tbody id="bench"></tbody></table>
  <div class="bench-note" id="benchnote"></div>
 </section>

 <section class="pt-panel" id="bubpanel" hidden>
  <header>Jake&rsquo;s Bubble Chart<span class="sub" id="bubsub"></span></header>
  <div id="bub"></div>
  <div class="bubkey">
   <span><i class="w"></i>winning record</span>
   <span><i class="l"></i>losing</span>
   <span><i class="e"></i>even</span>
   <span>bubble size = wins</span>
  </div>
  <details class="agree-tbl"><summary>table</summary><div id="bubtbl"></div></details>
 </section>

 <section class="pt-panel" id="oddspanel" hidden>
  <header>Making the playoffs<span class="sub" id="oddssub"></span></header>
  <div id="odds"></div>
  <div id="paths"></div>
 </section>

 <section class="pt-panel calc" id="calcpanel" hidden>
  <header>Run it yourself<span class="sub" id="calcsub"></span></header>
  <div class="bar">
   <button type="button" id="calcreset">back to projections</button>
   <span id="calchint"></span>
  </div>
  <div class="gms" id="calcgames"></div>
  <div id="calcout"></div>
 </section>

 <section class="pt-panel" id="closepanel" hidden>
  <header>Close games<span class="sub" id="closesub"></span></header>
  <div id="close"></div>
 </section>

 <section class="pt-panel" id="crowspanel" hidden>
  <header>Commissioner&rsquo;s rows<span class="sub">Jack&rsquo;s own rankings, 1st to 12th</span></header>
  <div id="crows"></div>
 </section>

 <section class="pt-panel" id="agreepanel" hidden>
  <header>Jack vs Olly<span class="sub" id="agreesub"></span></header>
  <div id="agree"></div>
  <details class="agree-tbl"><summary>table</summary><div id="agreetbl"></div></details>
 </section>

 <section class="pt-panel" id="chatpanel" hidden>
  <header>The chats<span class="sub">longest unbroken runs, playoffs excluded</span></header>
  <div class="chatcol">
   <div><div class="chead">Winners chat</div><div id="chatW"></div></div>
   <div><div class="chead circus">The Circus</div><div id="chatL"></div></div>
  </div>
 </section>

 <section class="pt-panel" id="nowpanel" hidden>
  <header>Who is in right now<span class="sub">weeks on the current thread</span></header>
  <div class="chatcol">
   <div><div class="chead">Winners chat</div><div id="nowW"></div></div>
   <div><div class="chead circus">The Circus</div><div id="nowL"></div></div>
  </div>
 </section>

 <section class="pt-panel" id="firstpanel" hidden>
  <header>New blood<span class="sub">a first-time champion</span></header>
  <div class="pt-mono-label" id="firsthead"></div>
  <div class="first" id="first"></div>
 </section>

 <div class="ticker" id="ticker" hidden>
  <span class="tag">Pike EV</span>
  <span class="win"><span class="track" id="tickertrack"></span></span>
 </div>

 <details class="pt-panel"><summary>The model</summary><div class="note" id="model"></div></details>
 <details class="pt-panel"><summary>The money rules</summary><div class="note">
   <p>Twelve owners, one <b>$SHARE</b> share each. The pot pays <b>8 / 3 / 1</b> shares to
   1st / 2nd / 3rd &mdash; and since you never win your own share back, what actually lands in
   your pocket is <b>7 / 2 / 0</b>: <b>+$P1</b>, <b>+$P2</b>, <b>break even</b>, and
   <b>&minus;$ENTRY</b> for everyone else. Third place is a push. The EV column is
   just that vector weighted by the odds, so it sums to zero across the league.</p>
   <p>The playoffs decide the money only. The <b>Shame Plaque</b> is the worst
   <b>regular-season</b> record (points-for breaks the tie) &mdash; ESPN's consolation
   ladder is ignored, the way the league ignores it.</p>
 </div></details>
</div>
"""

# The JS below is a RAW string, so a \uXXXX written in it survives Python intact
# and the BROWSER decodes it as a JavaScript escape.
#
# EDITING HAZARD: this block uses both conventions for the same character. The
# middot appears 6 times literally and 5 times as \u00b7; likewise the em dash.
# So a patch anchored on a line containing one will silently fail to match a line
# written the other way -- and some tooling decodes \u00b7 in the anchor before
# comparing, which fails against the escaped copy. The symptom is a substitution
# reporting no match on a line you can plainly see. Cost two rounds on 2026-09-23.
# Check the target line first (repr, or cat -A), or anchor on a plain-ASCII
# neighbour. Do not "normalise" one convention to the other in a drive-by edit:
# both render correctly, and rewriting them churns the diff for nothing.
SCRIPT = r"""
var P0 = __PARAMS__, H0 = __HISTORY__, SIMS = __SIMS__, SEED = 20260101;
var TAPE_RAW = __TAPE_RAW__;
var COMMISH = __COMMISH__;
var SEASON = P0.season;
var params = JSON.parse(JSON.stringify(P0));
var hist = JSON.parse(JSON.stringify(H0));
var baked = {}; P0.weeks.forEach(function(w){ baked[w.week] = w.state; });
var result = null, baseline = null, lastOk = P0.generated_at, feedOk = null, busy = false;
var dataStamp = P0.generated_at;

/* A published build starts with no data at all, so every clock on the page has
   to survive having nothing to show. */
var fmtWhen = function(v){
  if(!v) return null;
  var d = new Date(v);
  return isNaN(d.getTime()) ? null
    : d.toLocaleString([], {month:"short", day:"numeric", hour:"numeric", minute:"2-digit"});
};
var fmtUsd = function(v){ var s = v < 0 ? "−" : "+"; return s + "$" + Math.abs(Math.round(v)).toLocaleString(); };
var pct = function(v, d){ return (100*v).toFixed(d === undefined ? 1 : d) + "%"; };
var el = function(id){ return document.getElementById(id); };
var esc = function(t){ return String(t).replace(/[&<>"]/g, function(c){
  return {"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]; }); };

/* ---------- data: the bake next to us (Actions refreshes it), then live scores ---------- */
function json(url){
  return fetch(url, {cache: "no-store"}).then(function(r){
    if(!r.ok) throw new Error(url + " " + r.status);
    return r.json();
  });
}

/* Served from GitHub Pages the model data sits beside the page and is rewritten
   by the scheduled job; opened from disk those fetches fail and the bake stands. */
/* Served beside its data files (which the scheduled run rewrites), the page
   picks up fresh numbers without being rebuilt. Opened from a disk those fetches
   fail and the bake stands.

   The tape is also read from the repository itself. The copy beside us is only
   as fresh as the last DEPLOY, which happens once per run at the end, while the
   committed copy gains a point every few minutes as the run sweeps -- so the
   chart used to move in 45-minute steps no matter how dense the tape underneath
   it was. Both are fetched and the one further along wins, so raw going away
   costs nothing but the freshness. */
function nul(){ return null; }
function pullBake(){
  if(location.protocol === "file:") return Promise.resolve();
  var srcs = [json("ev_season.json").catch(nul), json("ev_history.json").catch(nul)];
  if(TAPE_RAW) srcs.push(json(TAPE_RAW + "ev_history.json").catch(nul));
  return Promise.all(srcs)
    .then(function(res){
      if(res[0] && res[0].teams && (!dataStamp || res[0].generated_at >= dataStamp)){
        params = res[0]; dataStamp = params.generated_at;
        baked = {}; params.weeks.forEach(function(w){ baked[w.week] = w.state; });
      }
      var tape = null;
      [res[1], res[2]].forEach(function(h){
        if(h && h.at && h.at.length && (!tape || h.at[h.at.length-1] > tape.at[tape.at.length-1])) tape = h;
      });
      if(tape) hist = tape;
    });
}

var PRO_TEAMS = null;      /* the pro schedule barely changes: fetch once */

function espn(view, extra){
  return json(params.read_base + "/seasons/" + params.season + "/segments/0/leagues/" +
              params.league_id + "?view=" + view + (extra || ""));
}

function proTeams(){
  if(PRO_TEAMS) return Promise.resolve(PRO_TEAMS);
  return json(params.read_base + "/seasons/" + params.season + "?view=proTeamSchedules_wl")
    .then(function(p){ PRO_TEAMS = p; return p; });
}

/* Between scheduled runs, keep the week in progress honest. One matchup call
   carries every week's result AND the live fields for the current period, so
   this is two requests, and only one of them repeats. */
function pullLive(){
  if(!params.league_id || !params.teams.length) return Promise.resolve();
  /* mMatchupScore carries the bracket (playoffTierType) but only the PREGAME
     projection; mScoreboard carries the live one but no bracket. Ask for both
     in the one call -- pricing a finished week off the pregame number credits
     teams with points they did not score. */
  return Promise.all([espn("mMatchupScore", "&view=mScoreboard&scoringPeriodId=" + params.current_week),
                      proTeams()])
    .then(function(res){
      var sched = res[0], pro = res[1];
      params.weeks = EVSim.buildWeeks(sched, params.reg_season_weeks, baked);
      EVSim.overlayLive(params, params.weeks, sched, pro, Date.now());
      params.weeks.forEach(function(w){ baked[w.week] = w.state; });
      params.current_week = EVSim.currentWeek(params.weeks);
      /* The regular season stops at week 14, so the bracket lives outside the
         week calendar entirely -- ESPN carries it as its own matchup periods
         tagged WINNERS_BRACKET. Without this the page sat on "week 14 ·
         pre-kick" all through the semi-finals. */
      params.bracket = EVSim.buildBracket(sched, pro, params, Date.now());
      if(params.bracket){
        var stage = EVSim.bracketPlaces(params, params.bracket, false);
        params.current_week = stage ? stage.week : params.bracket.first;
      }
    });
}

function refresh(){
  if(busy) return Promise.resolve();
  busy = true; paint();
  return pullBake()
    .then(pullLive)
    .then(function(){ lastOk = new Date().toISOString(); feedOk = true; })
    .catch(function(e){ feedOk = false; console.warn("feed", e); })
    .then(function(){ busy = false; run(); });
}

/* ---------- run ---------- */
function run(){
  result = EVSim.simulate(params, SIMS, SEED, false);
  var liveWeek = params.weeks.filter(function(w){ return w.state === "live"; })[0];
  baseline = liveWeek ? EVSim.simulate(params, SIMS, SEED, true) : null;
  logOdds();
  paint();
}

/* ---- the local tape ------------------------------------------------------
   The committed tape only gains a point when GitHub actually runs the job, and
   on a Sunday it mostly does not: the schedule asks for a run every fifteen
   minutes through the game windows and the afternoon this was written GitHub
   created NONE of the eleven it was asked for between 18:03 and 20:33. Every
   reading that day came from one push-triggered run taking three sweeps in a
   burst -- which is why the gaps WITHIN a run look like five minutes while the
   gaps between runs are hours.

   But this page re-simulates all twelve seasons in the browser every sixty
   seconds while a week is live, off ESPN's own live scores. It already knows
   the current odds; it was simply throwing them away. So it keeps its own
   readings for the day here.

   These are this device's observations, not a shared record: another owner
   opening the page builds his own, and clearing site data clears them. That is
   an acceptable trade for a chart whose whole question is "what happened this
   afternoon", and the chart marks which points came from where. */
var ODDS_KEY = "pike-ev-odds";
var ODDS_MAX = 600;                 /* a full day at one a minute, with room */

function oddsDayKey(){
  var d = new Date();
  return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
}

function localOdds(){
  try {
    var raw = localStorage.getItem(ODDS_KEY);
    if(!raw) return [];
    var box = JSON.parse(raw);
    return (box && box.day === oddsDayKey() && box.pts) ? box.pts : [];
  } catch(e){ return []; }
}

function logOdds(){
  if(!result || !result.teams) return;
  var live = params.weeks.filter(function(w){ return w.state === "live"; })[0];
  if(!live) return;                 /* nothing to watch between weeks */
  var pts = localOdds();
  var at = Math.floor(Date.now() / 1000);
  if(pts.length && at - pts[pts.length - 1][0] < 45) return;   /* one a minute */
  var row = [at, {}];
  result.teams.forEach(function(t){ row[1][t.team_id] = Math.round(t.p_playoffs * 1000) / 1000; });
  pts.push(row);
  while(pts.length > ODDS_MAX) pts.shift();
  try {
    localStorage.setItem(ODDS_KEY, JSON.stringify({day: oddsDayKey(), pts: pts}));
  } catch(e){}
}

function byId(res, id){ return res.teams.filter(function(t){ return t.team_id === id; })[0]; }
function teamParams(id){ return params.teams.filter(function(t){ return t.team_id === id; })[0]; }

/* ---------- the tape ---------- */
function series(tid, name){
  var col = (hist.series || {})[name || "ev"] || {};
  return (col[String(tid)] || []).map(Number);
}

function sinceWeekStart(tid){
  /* what this week has done to the number */
  var vals = series(tid, "ev"), weeks = hist.week || [];
  if(vals.length < 2) return null;
  var wk = params.current_week, base = null;
  for(var i = 0; i < vals.length; i++) if(weeks[i] < wk) base = vals[i];
  return base === null ? null : vals[vals.length-1] - base;
}

/* Change across a window, measured end to end over the SAME points the chart
   draws -- so the number and the line always agree about what they describe.
   `short` means the tape does not reach back as far as the range asked for, in
   which case we name the span we actually have instead of overclaiming: a "last
   24 hours" that really covers 12 is a lie the reader cannot see. */
function changeOver(tid, secs){
  var w = windowed(tid, secs);
  if(w.vals.length < 2) return null;
  var span = w.at[w.at.length - 1] - w.at[0];
  return {d: w.vals[w.vals.length - 1] - w.vals[0],
          hours: Math.max(1, Math.round(span / 3600)),
          /* not a faithful window: either the tape is too young to fill it, or we
             anchored past its edge to have two points. Say the span we really cover. */
          short: secs !== null && (!w.exact || span < secs * 0.75),
          fromRecon: !!w.recon[0]};
}

function path(vals, w, h, pad){
  var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
  if(hi === lo){ lo -= 1; hi += 1; }
  var n = vals.length;
  return {
    pts: vals.map(function(v, i){
      return [n === 1 ? w/2 : (i/(n-1))*w, h - pad - ((v-lo)/(hi-lo))*(h-2*pad)];
    }),
    y: function(v){ return h - pad - ((v-lo)/(hi-lo))*(h-2*pad); },
    lo: lo, hi: hi
  };
}

/* Stock-tape ranges. One selection shared by every open panel -- simpler than
   per-team state, and switching re-renders the chart in place rather than
   repainting, so the panel you are reading stays open. The tape is thinned after
   14 days (ev_history.KEEP_DENSE_DAYS), so the short ranges are dense while ALL
   gets sparser the further back you look.

   The shortest range is 6H, not 1H. A point is only written when the number moves
   $2 or the 6h heartbeat fires, and off-peak the job runs every 3 hours -- so an
   hour of tape holds one point six days a week and 1H sat permanently greyed.
   6H matches the heartbeat, which is the shortest window the tape can fill. */
var RANGES = [["6H", 21600], ["1D", 86400], ["1W", 604800], ["ALL", null]];
var chartRange = "ALL";

/* Which panels the reader has open, by team id. paint() rebuilds the whole table,
   and it runs every 60s while a week is live -- without this an expanded panel
   slams shut mid-read on Sunday, and the first tap on a row (which also claims
   your team, repainting) never appeared to expand at all. */
var openRows = {};

function windowed(tid, secs){
  var vals = series(tid, "ev"), at = hist.at || [], recon = hist.recon || [];
  if(at.length !== vals.length) return {vals: vals, at: at, recon: recon, exact: true};
  if(secs === null) return {vals: vals, at: at, recon: recon, exact: true};
  var cut = at[at.length - 1] - secs, first = -1;
  for(var i = 0; i < vals.length; i++){ if(at[i] >= cut){ first = i; break; } }
  if(first < 0) first = vals.length - 1;
  /* A window holding one point cannot draw a line, and with a 6h heartbeat that
     happens whenever the previous point sits just outside. Reach back one further
     so the line enters from the left edge, and flag it: the span is then wider
     than the range asked for, which the label has to say rather than round away. */
  var exact = true;
  if(vals.length - first < 2 && first > 0){ first -= 1; exact = false; }
  return {vals: vals.slice(first), at: at.slice(first),
          recon: recon.slice(first), exact: exact};
}

/* One place builds the panel's chart block, so the click redraw and the first
   render cannot drift apart. */
function chartBody(tid){
  return rangeButtons(tid) + rangeCallout(tid) + chart(tid);
}

function rangeButtons(tid){
  return '<div class="rng">' + RANGES.map(function(pair){
    var n = windowed(tid, pair[1]).vals.length;
    var off = n < 2;
    return '<button type="button" class="rb' + (pair[0] === chartRange ? " on" : "") +
      (off ? " off" : "") + '" data-range="' + pair[0] + '"' + (off ? " disabled" : "") +
      ' title="' + (off ? "not enough tape yet" : n + " points") + '">' + pair[0] + "</button>";
  }).join("") + "</div>";
}

function chart(tid){
  var secs = null;
  RANGES.forEach(function(pr){ if(pr[0] === chartRange) secs = pr[1]; });
  var w = windowed(tid, secs);
  var vals = w.vals, recon = w.recon, at = w.at;
  if(vals.length < 2) return '<div class="pt-mono-label">' + (secs === null ?
    "The tape starts filling as the season runs." :
    "Not enough tape in this window yet.") + "</div>";
  var W = 300, H = 120, p = path(vals, W, H, 12);
  var firstLive = recon.indexOf(0); if(firstLive < 0) firstLive = vals.length - 1;
  var seg = function(from, to, cls){
    if(to <= from) return "";
    var d = p.pts.slice(from, to+1).map(function(pt, i){
      return (i ? "L" : "M") + pt[0].toFixed(1) + " " + pt[1].toFixed(1); }).join(" ");
    return '<path class="ln ' + cls + '" d="' + d + '"/>';
  };
  var zeroY = (p.lo <= 0 && p.hi >= 0) ? p.y(0) : null;
  /* Inside a day every point carries the same date, so the axis has to switch
     to a clock or both ends read identically. */
  var sameDay = (at[at.length-1] - at[0]) <= 86400;
  var when = function(i){
    var d = new Date(at[i]*1000);
    return sameDay ? d.toLocaleTimeString([], {hour:"numeric", minute:"2-digit"})
                   : d.toLocaleDateString([], {month:"short", day:"numeric"});
  };
  return '<svg class="chart" viewBox="0 0 ' + W + ' ' + H + '">' +
    (zeroY !== null ? '<line class="zero" x1="0" y1="' + zeroY.toFixed(1) + '" x2="' + W + '" y2="' + zeroY.toFixed(1) + '"/>' : "") +
    seg(0, firstLive, "recon") + seg(firstLive, vals.length-1, "") +
    '<text x="0" y="9">' + fmtUsd(p.hi) + '</text>' +
    '<text x="0" y="' + (H-2) + '">' + fmtUsd(p.lo) + '</text>' +
    '<text x="' + W + '" y="' + (H-2) + '" text-anchor="end">' + when(at.length-1) + '</text>' +
    '<text x="60" y="' + (H-2) + '">' + when(0) + '</text></svg>' +
    '<div class="pt-mono-label">Dashed = reconstructed from completed weeks on today\'s projections; solid = recorded live.</div>';
}

/* ---------- render ---------- */
function paint(){
  if(!result) return;
  var teams = result.teams.slice().sort(function(a,b){ return b.ev_usd - a.ev_usd; });
  var live = params.weeks.filter(function(w){ return w.state === "live"; })[0];
  var done = params.weeks.filter(function(w){ return w.state === "final"; }).length;

  var brk = result.bracket;
  /* the bracket's games in front of us: the semis, then the final and the
     third-place game once ESPN has paired them */
  var champ = brk && brk.final;
  var games = !brk ? [] : (champ ? [brk.final, brk.third].filter(Boolean) : brk.semis);
  var brkOver = brk && games.every(function(g){ return g.state === "final"; });
  var brkLive = brk && !brkOver && (!champ || games.some(function(g){ return g.state === "live"; }));
  var brkWord = brkOver ? "final" : (brkLive ? "live" : "pre-kick");
  el("dot").className = "dot" + (busy ? " warn" : ((live || brkLive) ? " on" : ""));
  el("phase").textContent = busy ? "refreshing" :
      (brk ? (champ ? "championship · " + brkWord
                    : (brkLive ? "live · semifinals" : "semifinals · final"))
           : (live ? "live · week " + live.week
                   : "week " + params.current_week + " · pre-kick"));
  /* a refresh can finish inside a second, so "just now" is the only way a tap
     visibly lands */
  var age = lastOk ? (Date.now() - new Date(lastOk).getTime()) : null;
  var when = (age !== null && age >= 0 && age < 60000)
    ? "just now" : (fmtWhen(lastOk) || fmtWhen(dataStamp));
  el("stamp").textContent = busy ? "checking…"
    : (feedOk === false ? "offline · " : "updated ") + (when || "—");
  el("refresh").className = busy ? "busy" : "";

  paintHero(teams);

  /* Once the bracket starts, "14 of 14 weeks played" is the least interesting
     true thing on the panel: these four numbers now come off the live
     semi-final, not off simulated seasons. */
  el("moneysub").textContent = brk
      ? "final four \u00b7 priced off the live bracket"
      : done + " of " + params.reg_season_weeks + " weeks played \u00b7 " +
        (SIMS/1000) + "k seasons";

  el("money").innerHTML = teams.map(function(t){
    var sw = baseline ? t.ev_usd - byId(baseline, t.team_id).ev_usd : sinceWeekStart(t.team_id);
    var q = teamParams(t.team_id) || {};
    var hurt = (q.injuries || []).filter(function(i){ return i.on_ir || i.status === "OUT"; }).length;
    return '<tr class="row' + (String(t.team_id) === MINE ? " us" : "") + '" data-id="' + t.team_id + '">' +
      '<td><span class="tm">' + esc(t.abbrev) + (hurt ? ' <span class="hurt" title="' + hurt +
        ' out">✖</span>' : "") + '</span><span class="own">' + esc(t.owner) + '</span></td>' +
      '<td class="pt-num ev ' + (t.ev_usd >= 0 ? "pos" : "neg") + '">' + fmtUsd(t.ev_usd) +
        (sw !== null && Math.abs(sw) >= 1 ? '<span class="own">' + fmtUsd(sw) + '</span>' : "") + '</td>' +
      '<td class="pt-num">' + pct(t.p_playoffs, 0) + '</td>' +
      '<td class="pt-num hide-s">' + pct(t.p_money) + '</td>' +
      '<td class="pt-num">' + pct(t.p_champ) + '</td>' +
      '<td class="pt-num">' + pct(t.p_shame) + '</td></tr>' +
    '<tr class="detail" data-for="' + t.team_id + '" hidden><td colspan="6">' + detail(t) + '</td></tr>';
  }).join("");

  /* Delegated on the table, which survives the redraw. Binding per button and
     re-binding after would capture the REPLACED node, so the range would read
     stale and freeze after one click. */
  el("money").onclick = function(e){
    var b = e.target.closest ? e.target.closest(".rb") : null;
    if(!b) return;
    e.stopPropagation();                   /* the row's own handler closes the panel */
    if(b.disabled || b.classList.contains("off")) return;
    chartRange = b.dataset.range;
    /* redraw every open panel in place; a full paint() would collapse them all */
    Array.prototype.forEach.call(document.querySelectorAll(".chartbox"), function(box){
      var id = Number(box.dataset.team);
      box.innerHTML = chartBody(id);
    });
  };

  restoreRows();

  Array.prototype.forEach.call(document.querySelectorAll("tr.row"), function(tr){
    tr.onclick = function(){
      var id = tr.dataset.id;
      openRows[id] = !openRows[id];
      var d = document.querySelector('tr.detail[data-for="' + id + '"]');
      if (d) d.hidden = !openRows[id];
      /* first tap also claims the team, which repaints -- restoreRows() reopens it */
      if (!MINE) pickTeam(id);
    };
  });

  var shame = result.teams.slice().sort(function(a,b){ return b.p_shame - a.p_shame; }).slice(0, 6);
  var top = shame[0].p_shame || 1;
  el("gradegrid").innerHTML = gradeGrid(params.teams);
  renderBench(params);
  renderBub(params);
  renderOdds();
  renderPaths(result);
  renderCalc();
  renderClose(params);
  renderChats(params);
  renderFirst(result);
  renderCommishRows();
  renderAgree(result);
  el("shame").innerHTML = shame.map(function(t){
    return '<div class="bar"><span class="lab">' + esc(t.abbrev) + '</span>' +
      '<span class="track"><span class="fill" style="width:' + (100*t.p_shame/top).toFixed(1) + '%"></span></span>' +
      '<span class="pct">' + pct(t.p_shame) + '</span></div>';
  }).join("");

  var names = {}; params.teams.forEach(function(t){ names[t.team_id] = t.abbrev; });
  var note = el("booknote");

  /* ---- the bracket, once the regular season is done -------------------
     The semi-final is two NFL weeks added together and the final is one, so
     a half-played semi is a running aggregate, not a result: a side can be
     eighty points up and still be closer to a coin flip than it looks. The
     panel shows what is banked and what the pair is projected to finish on,
     so the price and the scoreboard can be read against each other. */
  if (brk) {
    /* Through the regular season the money table leads, because the whole
       league is still in it. In the bracket it is the wrong thing to open
       with: eight owners are out and read nothing but -$200 and four zeroes,
       while the thing the league is actually watching -- four teams, two
       games -- sits below the shame plaque. Lift it to the top for the three
       weeks it matters; next season it falls back on its own. */
    var wp = el("weekpanel"), mp = el("moneypanel");
    if (wp && mp && wp.previousElementSibling !== el("hero")) {
      mp.parentNode.insertBefore(wp, mp);
    }
    var round = games[0].weeks;
    el("wklabel").textContent = champ ? "Championship" : "Semifinals";
    el("wknum").textContent = "";
    el("wksub").textContent = champ ? "week " + brk.week + " \u00b7 " + brkWord
                                    : (brkOver ? "final" : "live");
    if (note) note.textContent = (champ ? "NFL week " + brk.week + " only"
      : "NFL weeks " + params.bracket.first + "\u2013" + (params.bracket.first + round - 1) +
        " added together") + " \u00b7 fair odds, the two sides add to 100%";
    /* what each place takes home, off the payout table: net of the buy-in, so
       third's zero is his own share handed back */
    var pay = function(place){ return Number((params.payout_usd || {})[String(place)]) || 0; };
    var cash = function(n){ return "<b>$" + Math.round(n).toLocaleString() + "</b>"; };
    var stake = function(g){
      if (!champ) return "winner plays for the " + cash(pay(1));
      if (g === brk.final) return "winner takes " + cash(pay(1)) + " \u00b7 loser gets " + cash(pay(2));
      return "3rd gets the " + cash(pay(3) - pay(4)) + " buy-in back \u00b7 4th gets nothing";
    };
    el("week").innerHTML = games.map(function(g){
      var hw = g.p_home >= 0.5;
      var side = function(which, win){
        var ahead = g.state === "future";      /* nothing scored: show the projection */
        return '<span class="' + (win ? "win" : "lose") + '">' + esc(names[g[which]]) + " " +
          g[which + (ahead ? "_proj" : "_points")].toFixed(1) + "</span>" +
          (g.state === "final" ? "" : "<small>" + (ahead ? "projected"
            : "proj " + g[which + "_proj"].toFixed(0)) + "</small>");
      };
      return '<div class="m">' +
        (champ ? '<span class="gname">' + (g === brk.final ? "The final"
          : "Playoff plaque game <i>3rd vs 4th</i>") + '</span>' : "") +
        '<span class="side">' + side("away", !hw) + '</span>' +
        '<span class="odds">' + (hw ? "" : "\u25c2 ") + pct(Math.max(g.p_home, 1-g.p_home), 0) +
          (hw ? " \u25b8" : "") + '</span>' +
        '<span class="side r">' + side("home", hw) + '</span>' +
        '<span class="swingline">' + stake(g) + '</span></div>';
    }).join("");
  } else {

  var wk = live ? live.week : params.current_week;
  el("wklabel").textContent = "Week";
  el("wknum").textContent = wk;
  el("wksub").textContent = live ? "live" : (baked[wk] === "final" ? "final" : "projected");
  if (note) note.textContent = baked[wk] === "final" ? ""
    : "fair odds \u2014 no juice, so the two sides add to 100%";
  el("week").innerHTML = EVSim.weekOdds(params, wk).map(function(m){
    var hw = m.p_home >= 0.5;
    var score = function(side, win){
      var pts = m[side + "_points"], proj = m[side + "_proj"];
      var shown = (m.state === "future") ? proj.toFixed(0) : pts.toFixed(1);
      return '<span class="' + (win ? "win" : "lose") + '">' + esc(names[m[side]]) + " " + shown + "</span>" +
        (m.state === "live" ? "<small>proj " + proj.toFixed(0) + "</small>" : "");
    };
    /* what the game is worth: the bigger of the two sides' win-minus-lose swing */
    var stake = 0;
    result.teams.forEach(function(t){
      if ((t.team_id === m.home || t.team_id === m.away) && t.stakes){
        stake = Math.max(stake, t.stakes.ev_win - t.stakes.ev_lose);
      }
    });
    return '<div class="m"><span class="side">' + score("away", !hw) + '</span>' +
      '<span class="odds">' + (hw ? "" : "◂ ") + pct(Math.max(m.p_home, 1-m.p_home), 0) +
        (hw ? " ▸" : "") + '</span>' +
      '<span class="side r">' + score("home", hw) + '</span>' +
      bookRow(m, names) +
      (stake >= 1 ? '<span class="swingline">worth <b>$' +
        Math.round(stake).toLocaleString() + '</b> to the winner</span>' : "") + '</div>';
  }).join("");
  }

  paintMovers(teams);
  paintTicker(teams);

  var m = params.model || {};
  // how much of any team's estimate is its own results is a league-wide fact —
  // every team has played the same number of weeks — so read it off the first one
  var ref = teams[0] || {games: 0, post_weight: 0};
  el("model").innerHTML =
    "<p>Every owner's number is <b>" + (SIMS/1000) + ",000 simulated seasons</b> played out on the real " +
    "remaining schedule, then priced with the 8/3/1 share vector.</p><ul>" +
    "<li><b>Strength comes from ESPN, live.</b> Each roster runs through a bye-aware lineup " +
      "optimizer on ESPN's own projections — re-cut continuously, so a ruled-out starter " +
      "drops that team the moment ESPN marks him. Players on IR or ruled out are not in the " +
      "lineup; the next man up is, at his projection. Currently <b>" +
      Object.keys(m.injury_counts || {}).map(function(k){
        return m.injury_counts[k] + " " + k.toLowerCase().replace("_", " "); }).join(", ") +
      "</b> across the league.</li>" +
    "<li><b>Results shrink toward the roster</b>, they do not replace it: weekly scores swing about <b>" +
      params.sigma.toFixed(1) + " pts</b>, far more than the roster projection still leaves uncertain " +
      "(about <b>" + params.tau_prior.toFixed(1) + "</b>), so after <b>" + ref.games + " games</b> a " +
      "team's own results carry <b>" + pct(ref.post_weight, 0) + "</b> of its estimate. A hot start is mostly schedule.</li>" +
    "<li><b>During games</b> the week in progress uses ESPN's live projection, with the uncertainty " +
      "scaled by the share of each lineup that has not kicked off yet — real kickoff times, so " +
      "a Sunday-morning slate is all risk and a Monday-night one is nearly settled.</li>" +
    "<li><b>Playoffs:</b> top four by record (points-for breaks ties), two-week semifinals (1v4, 2v3), " +
      "then the final and the third-place game. The <b>Shame Plaque</b> is the worst regular-season " +
      "record — the bracket never touches it.</li>" +
    "<li><b>Where the projections come from:</b> two independent forecasts, per week, " +
      "never a preseason total. ESPN's own published number for the week it publishes " +
      "one, and <b>Sleeper</b>'s week-by-week projections (run through this league's " +
      "scoring rules) for every week after — currently <b>" +
      pct(m.matchup_coverage || 0, 0) + "</b> of rostered players matched, source " +
      "<code>" + esc(m.projection_source || "blend") + "</code>. A season-long total is " +
      "cut in August and never marked down, so it is not used: a player ruled out for " +
      "the year still carries a full-season figure in it. The " + (m.unpriced || 0) + " " +
      "players neither source prices count as zero rather than inherit a stale guess.</li>" +
    "<li><b>Calibration:</b> the league level is nudged <code>×" +
      (m.calibration_scale || 1) + "</code> — " + esc(m.calibrated_to || "") + " — so the " +
      "model's points-per-week matches what the league is actually scoring.</li>" +
    "<li><b>Soft spots:</b> the form term compares each team's results against <i>today's</i> roster, " +
      "so a rebuilt team reads slightly off; a weekly OUT removes a player from that week, and a " +
      "longer absence shows up as Sleeper's week-by-week line staying empty until it expects " +
      "him back. Data as of <b>" +
      (fmtWhen(dataStamp) || "not loaded") +
      "</b>.</li></ul>";
}

/* The card at the top is whoever is looking. Until someone picks a team it
   cycles the whole league, so a first-time visitor sees everybody and a regular
   sees himself. */
var MINE = null, rotateAt = 0;
try { MINE = localStorage.getItem("pike-ev-team"); } catch(e) {}

function pickTeam(id){
  MINE = id === null ? null : String(id);
  try {
    if (MINE === null) localStorage.removeItem("pike-ev-team");
    else localStorage.setItem("pike-ev-team", MINE);
  } catch(e) {}
  paint();
}

/* Letter grades for a lineup, so strength reads at a glance instead of as nine
   decimals. Graded WITHIN the position -- a WR is never measured against an RB.

   Absolute, not a curve. The scale is anchored at both ends by real quantities:
   the floor is the streaming line (what that position yields off the wire, which
   already assumes the flex splits ~50/50 RB/WR), and the ceiling is the 90th
   percentile of everyone starting that position. So F means literally "you could
   sign this guy today" and A means "near the top of the position" -- and if a
   roster is genuinely stacked it shows nine A's rather than being forced into a
   spread. The 90th percentile rather than the single best keeps one outlier (a
   Gibbs at RB) from dragging every other grade down a letter.

   Recomputed from params on every render, so it follows the data. */
function gradeScale(){
  var rep = (params.model || {}).replacement || {};
  var pool = {};
  params.teams.forEach(function(t){
    (t.starters || []).forEach(function(s){
      var pos = s.pos || s.slot;
      (pool[pos] = pool[pos] || []).push(s.proj);
    });
  });
  var out = {};
  Object.keys(pool).forEach(function(pos){
    /* No wire for this key means it is not a real position -- an older params
       file without `pos`, so the slot name ("FLEX") landed here. Skip it: a
       missing floor would make the ratio come out near 1 and grade everyone A,
       which is worse than showing no grade at all. */
    if(!rep[pos]) return;
    var v = pool[pos].slice().sort(function(a, b){ return a - b; });
    var i = 0.9 * (v.length - 1), lo = Math.floor(i), hi = Math.min(lo + 1, v.length - 1);
    /* No rate_scale here: replacement levels are now measured in weekly points
       already (they rank the league on the same live per-week numbers the
       starters carry), so lifting them again would move the floor up 13% and
       mark every grade a letter too harsh. */
    out[pos] = {wire: rep[pos], top: v[lo] + (v[hi] - v[lo]) * (i - lo)};
  });
  return out;
}

/* Surname for a tight column. Naive last-word fails twice here: "James Cook III"
   becomes "III", and "Bengals D/ST" becomes "D/ST" for a slot already labelled
   DST. Drop generational suffixes, and for a defence keep the city. */
var NAME_SUFFIX = {"JR": 1, "JR.": 1, "SR": 1, "SR.": 1, "II": 1, "III": 1, "IV": 1, "V": 1};
function shortName(name){
  var parts = String(name || "").trim().split(/\s+/);
  if(parts.length > 1 && parts[parts.length - 1] === "D/ST") return parts.slice(0, -1).join(" ");
  while(parts.length > 1 && NAME_SUFFIX[parts[parts.length - 1].toUpperCase()]) parts.pop();
  return parts[parts.length - 1] || name;
}

function gradeOf(scale, pos, proj){
  var s = scale[pos];
  if(!s || s.top <= s.wire) return "";          /* ungradeable -> caller shows the number */
  if(proj <= s.wire) return "F";
  var x = (proj - s.wire) / (s.top - s.wire);
  /* Cutoffs set so the league lands near a fifth in each letter: today that is
     A 19% B 19% C 22% D 18% F 21%. That is a one-time calibration, NOT a curve --
     the numbers below are fixed, so as rosters change the shares drift, and a
     genuinely stacked league would show more As rather than being forced back to
     a fifth. F needed no cutoff at all: "at or below the streaming line" already
     catches 21%, and it is the one band that means something on its own. */
  return x >= 0.80 ? "A" : x >= 0.40 ? "B" : x >= 0.20 ? "C" : "D";
}

/* ---- the roster grade grid -------------------------------------------------
   gradeOf() gives a player one of five letters. An AVERAGE of those wants finer
   resolution than A/B/C/D/F, so any averaged cell renders on the fifteen-step
   scale: the 0-4 points behind the letters, cut into fifteen equal steps of
   0.267. That is the whole rule -- no curve, no rounding to the nearest whole
   letter, and F+ and F- are real outcomes rather than decoration.

   The overall column is a STRAIGHT average over every rostered player, not the
   mean of the position cells. Those differ whenever a team is unevenly spread,
   and the straight one is what was asked for: six RBs count six times. */
var GRADE_PTS = {A: 4, B: 3, C: 2, D: 1, F: 0};

/* What each starter is worth in the Avg column. A straight nine-way average
   let kicker and defence set two ninths of a team's grade, and those are the
   two positions whose grades turn on about a point a week -- half the league
   lands under the wire at both, which dragged every average down without
   saying anything true about the team. At 1 unit against 2 for the skill
   positions they are 2/15 of the grade instead of 2/9. The per-position cells
   are unaffected: everyone in a cell plays the same position, so the weight
   cancels. */
var GRADE_W = {QB: 2, RB: 2, WR: 2, TE: 1, K: 1, DST: 1};
var GRADE_15 = ["F-", "F", "F+", "D-", "D", "D+", "C-", "C", "C+",
                "B-", "B", "B+", "A-", "A", "A+"];

function avgGrade(pts, wts){
  if(!pts.length) return "";
  var m = 0, tot = 0, i;
  for(i = 0; i < pts.length; i++){
    var w = wts ? wts[i] : 1;
    m += pts[i] * w; tot += w;
  }
  if(!tot) return "";
  m /= tot;
  /* Each plain letter sits at the CENTRE of its band, not at its edge: F=1,
     D=4, C=7, B=10, A=13. Spreading 0-4 uniformly across the fifteen instead
     puts the boundaries half a letter off, and it shows -- two D players came
     out D- and a lineup of straight Bs came out B+. A team of straight As
     grades A, which is why A+ and F- cannot be reached by averaging: you
     cannot beat every player being the best grade there is. */
  return GRADE_15[Math.max(0, Math.min(GRADE_15.length - 1, Math.round(3 * m + 1)))];
}

/* Columns are fixed so every row lines up and the table never needs a sideways
   scroll on a phone. DST is the widest header, hence the abbreviation. */
var GRID_POS = ["QB", "RB", "WR", "TE", "K", "DST"];

function gradeGrid(teams){
  var scale = gradeScale();
  var rows = teams.map(function(t){
    var byPos = {}, all = [], wts = [];
    /* STARTERS, not the whole roster -- these are the same nine players, with
       the same grades, that the full-strength lineup card shows above. Averaging
       the bench in made the grid contradict the card: Glow's RBs read B and C
       up there and D- down here, because four benched RBs were dragging it. A
       flex player counts in the position he actually plays, per the same rule
       the card uses. */
    (t.starters || []).forEach(function(r){
      var g = gradeOf(scale, r.pos || r.slot, r.proj);
      if(!g && g !== "F") return;               /* no wire for that slot -> ungradeable */
      var v = GRADE_PTS[g];
      if(v === undefined) return;
      var pos = r.pos || r.slot;
      (byPos[pos] = byPos[pos] || []).push(v);
      all.push(v); wts.push(GRADE_W[pos] === undefined ? 1 : GRADE_W[pos]);
    });
    var num = 0, den = 0;
    for(var i = 0; i < all.length; i++){ num += all[i] * wts[i]; den += wts[i]; }
    return {t: t, byPos: byPos, all: all, wts: wts, mean: den ? num / den : -1};
  }).filter(function(r){ return r.all.length; });

  rows.sort(function(a, b){ return b.mean - a.mean; });

  var head = '<tr><th class="rk"></th><th class="tm">Team</th>' +
    GRID_POS.map(function(p){ return '<th>' + p + '</th>'; }).join("") +
    '<th class="ov">Avg</th></tr>';

  var body = rows.map(function(r, i){
    var cells = GRID_POS.map(function(pos){
      var g = avgGrade(r.byPos[pos] || []);
      return '<td class="' + gradeClass(g) + '">' + (g || "&mdash;") + '</td>';
    }).join("");
    var ov = avgGrade(r.all, r.wts);
    return '<tr' + (r.t.is_us ? ' class="us"' : '') + '><td class="rk">' + (i + 1) +
      '</td><td class="tm">' + esc(r.t.abbrev || shortName(r.t.owner)) + '</td>' +
      cells + '<td class="ov ' + gradeClass(ov) + '">' + ov + '</td></tr>';
  }).join("");

  return '<table class="pt-table gradegrid"><thead>' + head +
    '</thead><tbody>' + body + '</tbody></table>';
}

/* One colour band per letter family, so the grid reads at a glance without
   becoming a heat map that implies more precision than five letters carry. */
function gradeClass(g){
  var c = String(g || "").charAt(0);
  return c === "A" ? "gA" : c === "B" ? "gB" : c === "C" ? "gC"
       : c === "D" ? "gD" : c === "F" ? "gF" : "";
}

/* ---- the chats -------------------------------------------------------------
   Two text threads: a winning record puts you in the Winners chat, a losing one
   puts you in the Circus with the other clowns. Exactly .500 is limbo -- off
   both threads, and the streak ends there (MP's rule). Playoffs do not count,
   and membership carries over the offseason: end week 14 in a chat and you are
   still in it at week 1 next year, which is what makes these runs span seasons.

   Everything through 2025 is settled history, computed once from seventeen
   seasons of weekly results and frozen here. `carry` is each owner's live
   streak at the end of 2025 week 14; the page walks this season's completed
   weeks forward from it, so the board stays current without re-deriving the
   archive the public repo does not hold.

   One identity note, as with the champion roll: MP took the team over in 2016,
   so weekly results before that under the old handle are not his. */
var CHAT_HIST = {"through":2025,"W":[{"owner":"Glowacki","len":33,"from":[2018,1],"to":[2020,5]},{"owner":"Regan","len":28,"from":[2013,1],"to":[2014,14]},{"owner":"Brabston","len":25,"from":[2016,13],"to":[2018,9]},{"owner":"Jakes","len":21,"from":[2019,9],"to":[2021,1]},{"owner":"Glowacki","len":21,"from":[2022,11],"to":[2024,3]},{"owner":"Brabston","len":20,"from":[2009,5],"to":[2010,10]},{"owner":"daufford","len":19,"from":[2010,7],"to":[2011,11]},{"owner":"Rizzo","len":18,"from":[2020,11],"to":[2021,14]},{"owner":"Parrott","len":18,"from":[2024,11],"to":[2025,14]},{"owner":"SketchLayout","len":17,"from":[2011,3],"to":[2012,5]},{"owner":"Rizzo","len":17,"from":[2014,1],"to":[2015,3]},{"owner":"Jakes","len":17,"from":[2022,1],"to":[2023,3]},{"owner":"Regan","len":15,"from":[2021,1],"to":[2022,1]},{"owner":"Raizin","len":15,"from":[2021,1],"to":[2022,1]}],"L":[{"owner":"OConnor","len":29,"from":[2009,1],"to":[2011,1]},{"owner":"Krueger","len":29,"from":[2019,1],"to":[2021,1]},{"owner":"Jakes","len":28,"from":[2014,1],"to":[2015,14]},{"owner":"OConnor","len":28,"from":[2015,1],"to":[2016,14]},{"owner":"McQuiston","len":28,"from":[2017,1],"to":[2018,14]},{"owner":"Glowacki","len":24,"from":[2012,5],"to":[2013,14]},{"owner":"Goldner","len":23,"from":[2021,5],"to":[2022,13]},{"owner":"Jakes","len":17,"from":[2017,3],"to":[2018,5]},{"owner":"Dabrowski","len":17,"from":[2021,3],"to":[2022,5]},{"owner":"Parrott","len":17,"from":[2023,1],"to":[2024,3]},{"owner":"OConnor","len":15,"from":[2013,1],"to":[2014,1]},{"owner":"SketchLayout","len":15,"from":[2013,3],"to":[2014,3]},{"owner":"Raizin","len":15,"from":[2019,1],"to":[2020,1]},{"owner":"Kennedy","len":15,"from":[2021,1],"to":[2022,1]}],"carry":{"McQuiston":{"side":"L","len":14,"from":[2025,1]},"Krueger":{"side":"W","len":10,"from":[2025,5]},"Kennedy":{"side":"L","len":8,"from":[2025,7]},"Brabston":{"side":"L","len":8,"from":[2025,7]},"Glowacki":{"side":"W","len":4,"from":[2025,11]},"OConnor":{"side":"-","len":0,"from":null},"Dabrowski":{"side":"L","len":14,"from":[2025,1]},"Regan":{"side":"W","len":12,"from":[2025,3]},"Jakes":{"side":"-","len":0,"from":null},"Rizzo":{"side":"L","len":4,"from":[2025,11]},"Parrott":{"side":"W","len":18,"from":[2024,11]},"Raizin":{"side":"-","len":0,"from":null}}};
var CHAT_ALIAS = {"Raizin": "Gypsy"};          // standings name -> ESPN name


function chatStreaks(params){
  /* Walk this season's SETTLED weeks forward from each owner's 2025 carry-in,
     so a run that started years ago keeps counting and a new one can climb
     onto the board mid-season. Unsettled weeks are skipped: a live week has no
     record yet. */
  var byId = {};
  (params.teams || []).forEach(function(t){ byId[t.team_id] = t; });
  var rec = {}, live = {};
  (params.teams || []).forEach(function(t){
    var hist = null;
    for(var k in CHAT_HIST.carry){
      var nm = CHAT_ALIAS[k] || k;
      if(String(t.owner).toLowerCase().indexOf(nm.toLowerCase()) >= 0){
        hist = CHAT_HIST.carry[k]; break;
      }
    }
    rec[t.team_id] = [0, 0];
    live[t.team_id] = hist
      ? {side: hist.side, len: hist.len, carried: hist.len, from: hist.from}
      : {side: "-", len: 0, carried: 0, from: null};
  });

  (params.weeks || []).slice().sort(function(a,b){ return a.week-b.week; })
    .forEach(function(wk){
      if(wk.state !== "final") return;
      (wk.matchups || []).forEach(function(m){
        if(m.home_points === m.away_points) return;
        var hw = m.home_points > m.away_points;
        if(rec[m.home]) rec[m.home][hw ? 0 : 1]++;
        if(rec[m.away]) rec[m.away][hw ? 1 : 0]++;
      });
      for(var id in rec){
        var w = rec[id][0], l = rec[id][1];
        var side = w > l ? "W" : (l > w ? "L" : "-");
        var st = live[id];
        if(side === "-"){ st.side = "-"; st.len = 0; st.from = null; }
        else if(st.side === side){ st.len++; }
        else { st.side = side; st.len = 1; st.from = [CHAT_HIST.through + 1, wk.week]; }
      }
    });

  /* merge any live run that outranks the archive */
  var board = {W: CHAT_HIST.W.slice(), L: CHAT_HIST.L.slice()};
  for(var id2 in live){
    var st2 = live[id2], t2 = byId[id2];
    if(!t2 || st2.side === "-" || !st2.len) continue;
    board[st2.side] = board[st2.side].filter(function(r){
      return !(st2.carried && r.to && r.to[0] === CHAT_HIST.through &&
               String(t2.owner).toLowerCase().indexOf(
                 (CHAT_ALIAS[r.owner] || r.owner).toLowerCase()) >= 0);
    });
    board[st2.side].push({owner: shortName(t2.owner), len: st2.len,
                          from: st2.from, to: null, live: true});
  }
  ["W","L"].forEach(function(k){
    board[k].sort(function(a,b){ return b.len - a.len; });
    board[k] = board[k].slice(0, 10);
  });
  return {board: board, live: live, byId: byId};
}

function renderChats(params){
  var r = chatStreaks(params);
  function list(side){
    return r.board[side].map(function(x, i){
      var yy = function(y){ return "&rsquo;" + String(y).slice(2); };
      var when = x.live
        ? '<span class="onnow">' + (x.from ? yy(x.from[0]) + "&ndash;now" : "now") + '</span>'
        : (x.from[0] === x.to[0] ? yy(x.from[0])
           : yy(x.from[0]) + "&ndash;" + yy(x.to[0]));
      return '<div class="srow' + (x.live ? " on" : "") + '">' +
        '<span class="n">' + (i+1) + '</span>' +
        '<span class="wk">' + x.len + '</span>' +
        '<span class="nm">' + esc(x.owner) + '</span>' +
        '<span class="yr">' + when + '</span></div>';
    }).join("");
  }
  el("chatW").innerHTML = list("W");
  el("chatL").innerHTML = list("L");
  el("chatpanel").hidden = false;

  /* Same walk, different question: not the longest runs ever but how long each
     of the twelve has been sitting where it is now. A carried note matters --
     two weeks that began last season is a different thing from two weeks that
     began this one. */
  function now(side){
    var rows = [];
    for(var id in r.live){
      var st = r.live[id], t = r.byId[id];
      if(!t || st.side !== side) continue;
      rows.push({t: t, len: st.len, carried: st.carried});
    }
    rows.sort(function(a, b){ return b.len - a.len; });
    if(!rows.length) return '<div class="srow"><span class="nm">&mdash;</span></div>';
    return rows.map(function(x){
      return '<div class="srow' + (x.t.is_us ? " us" : "") + '">' +
        '<span class="wk">' + x.len + '</span>' +
        '<span class="nm">' + esc(x.t.abbrev) + '</span></div>';
    }).join("");
  }
  el("nowW").innerHTML = now("W");
  el("nowL").innerHTML = now("L");
  el("nowpanel").hidden = false;
}


/* ---- a first-time champion -------------------------------------------------
   Seventeen seasons, eight different winners, and five of them are still in the
   league. This panel asks the only question that makes a 0.1% team interesting:
   does the trophy go somewhere it has never been?

   The years are written down here because this repository has no history of its
   own -- it prices the season in front of it. They are league facts everyone
   already knows, they change at most once a year, and keeping them in one named
   constant beats deriving them from a standings file this repo does not have.

   Matched by surname against the owner name, with ONE exception that matters:
   the league's standings call Gypsy by his own surname, Raizin, and ESPN calls
   him Dirty Gypsy. Matching on either string finds nothing in the other, which
   would have quietly counted a seven-time contender as a past winner. */
var CHAMPS = {
  "Glowacki":  [2020, 2021, 2022, 2025],
  "Regan":     [2013, 2015, 2017],
  "Brabston":  [2009, 2023],
  "Kennedy":   [2018],
  // 2016 was won as "GoAhead Eagles", which the standings file still files under
  // the old handle SketchLayout. MP TOOK THE TEAM OVER in 2016 and counts from
  // then on, so the account is two people: 2009-2015 belongs to whoever had it
  // before him (2011's "Evanston's Heisman" included) and 2016 onwards is his.
  // A handle is not an owner, which is the whole reason this list is keyed by
  // hand rather than lifted from the standings.
  "Parrott":   [2016, 2024]
};

function titlesFor(owner){
  var o = String(owner || "").toLowerCase();
  for(var k in CHAMPS){ if(o.indexOf(k.toLowerCase()) >= 0) return CHAMPS[k]; }
  return [];
}

function renderFirst(result){
  var teams = (result && result.teams) || [];
  if(!teams.length) return;
  var rows = teams.map(function(t){
    return {t: t, yrs: titlesFor(t.owner)};
  }).sort(function(a, b){ return b.t.p_champ - a.t.p_champ; });

  var fresh = rows.filter(function(r){ return !r.yrs.length; });
  var p = fresh.reduce(function(a, r){ return a + r.t.p_champ; }, 0);

  el("firsthead").innerHTML = '<b>' + pct(p) + '</b> chance the trophy goes ' +
    'somewhere it has never been &mdash; ' + fresh.length + ' of ' + rows.length +
    ' teams have never won.';
  el("first").innerHTML = rows.map(function(r){
    var tag = r.yrs.length
      ? '<span class="held">' + r.yrs.length + '&times; &middot; ' +
        r.yrs.join(", ") + '</span>'
      : '<span class="seeking">never won</span>';
    return '<div class="frow' + (r.t.is_us ? " us" : "") +
      (r.yrs.length ? "" : " nv") + '">' +
      '<span class="ab">' + esc(r.t.abbrev || shortName(r.t.owner)) + '</span>' +
      '<span class="pc">' + pct(r.t.p_champ) + '</span>' + tag + '</div>';
  }).join("");
  el("firstpanel").hidden = false;
}

/* ---- the commissioner's rows ---------------------------------------------
   He posts his rankings as rows of emoji, 1st through 12th, and the interesting
   thing is not any single week but the movement: a column per posting, a row
   per place, so you read an emoji ACROSS to watch a team climb or fall.

   Nothing derives this -- it is typed into data/commish_ranks.json from what he
   posts, one entry per week, newest last. The panel hides itself when there is
   nothing to show. */
function commishRows(c){
  var cols = (c && c.columns) || [], owners = (c && c.owners) || {};
  if(!cols.length) return "";
  var places = 0;
  cols.forEach(function(col){ places = Math.max(places, (col.order || []).length); });

  /* where each emoji sat in the previous column, so a cell can show its move */
  var prev = cols.map(function(col, i){
    var at = {};
    if(i > 0) (cols[i - 1].order || []).forEach(function(e, j){ at[e] = j; });
    return at;
  });

  var head = '<tr><th class="pl"></th>' + cols.map(function(col){
    return '<th>' + esc(col.label || "") + '</th>';
  }).join("") + '</tr>';

  var rows = "";
  for(var r = 0; r < places; r++){
    var cells = cols.map(function(col, i){
      var e = (col.order || [])[r];
      if(!e) return "<td></td>";
      var who = owners[e] || "";
      var was = prev[i][e], mv = "";
      if(was !== undefined && was !== r){
        var d = was - r;                        /* positive = climbed */
        mv = '<span class="mv ' + (d > 0 ? "pt-up" : "pt-down") + '">' +
             (d > 0 ? "↑" : "↓") + Math.abs(d) + '</span>';
      }
      return '<td title="' + esc(who) + '">' + e + mv + '</td>';
    }).join("");
    rows += '<tr><td class="pl">' + (r + 1) + '</td>' + cells + '</tr>';
  }
  /* With one or two postings a full-width fixed table strands each emoji in the
     middle of a huge column. Size it to the columns it actually has until there
     are enough weeks to fill the panel, then let it stretch. */
  var w = cols.length >= 8 ? "100%" : (2.4 + cols.length * 3.2).toFixed(1) + "em";
  return '<table class="crows" style="width:' + w + '"><thead>' + head +
         '</thead><tbody>' + rows + '</tbody></table>';
}

/* ---- eye vs model --------------------------------------------------------
   Jack ranks the league by eye; Olly -- the public EV model -- ranks it by 20,000
   simulated seasons. Plotting one against the other asks the only interesting
   question: where do they DISAGREE, and is the disagreement about us?

   Both axes run 12th..1st so that 1st-1st is the top right and the worst team
   sits bottom left -- the direction people expect "good" to be. A team on the
   dashed diagonal is one both methods see the same way; distance from it is the
   whole story, so the diagonal is drawn and nothing else competes with it.

   The emoji IS the mark, and it is the ONLY mark. It is the league's own name for
   each owner (see the chain), so there is no legend to read and no swatch to
   decode. An earlier cut ringed each one in a diverging colour for the direction
   of disagreement; that encoding was redundant the moment the diagonal was drawn,
   because above the line already MEANS the model rates him higher. Two channels
   saying one thing is one channel too many, and the rings fought twelve already
   saturated glyphs for attention. */
var AGREE_BAND = 1;                              /* +/-1 place reads as agreement */

function agreeRows(result, c){
  var cols = (c && c.columns) || [], owners = (c && c.owners) || {};
  if(!cols.length || !result || !result.teams) return null;
  var last = cols[cols.length - 1], order = last.order || [];
  if(order.length < 2) return null;

  /* our side: the live EV ranking, the same sort the money table uses */
  var ours = result.teams.slice().sort(function(a, b){ return b.ev_usd - a.ev_usd; });
  var rank = {}, ev = {};
  ours.forEach(function(t, i){ rank[t.owner] = i + 1; ev[t.owner] = t.ev_usd; });

  /* his side, matched by owner name -- the emoji table carries surnames, the
     league carries full names, so match on substring the way everything else
     in this project does */
  var rows = [];
  order.forEach(function(e, i){
    var who = owners[e];
    if(!who) return;
    var hit = null;
    for(var k in rank){
      if(k.toLowerCase().indexOf(who.toLowerCase()) >= 0){ hit = k; break; }
    }
    if(hit === null) return;
    rows.push({emoji: e, who: who, owner: hit, jack: i + 1,
               mine: rank[hit], ev: ev[hit], gap: rank[hit] - (i + 1)});
  });
  /* An emoji whose name does not match any ESPN owner is DROPPED, and a silently
     short chart is worse than a loud one: the first build of this quietly plotted
     11 of 12 because the rankings file said "Raizin" where the league says "Dirty
     Gypsy". Unmatched names are counted and surfaced in the subtitle. */
  var missed = order.length - rows.length;
  return rows.length >= 2
    ? {rows: rows, label: last.label || "", n: order.length, missed: missed}
    : null;
}

function agreeChart(d){
  var N = d.n, W = 240, H = 196, L = 32, T = 13, R = 14, B = 28, PAD = 9;
  var pw = W - L - R, ph = H - T - B;
  /* Reversed: place 1 lands at the far/top end of each axis, so 1st-1st is the
     top right. PAD insets the scale by one mark radius -- without it the 12th
     place sits exactly on the frame and the last emoji hangs outside the plot,
     on top of its own axis label. */
  function X(p){ return L + PAD + (pw - 2*PAD) * (N - p) / (N - 1); }
  function Y(p){ return T + PAD + (ph - 2*PAD) * (p - 1) / (N - 1); }

  var g = "", i;
  for(i = 1; i <= N; i++){
    g += '<line class="gl" x1="' + X(i).toFixed(1) + '" y1="' + T +
         '" x2="' + X(i).toFixed(1) + '" y2="' + (T + ph) + '"/>' +
         '<line class="gl" x1="' + L + '" y1="' + Y(i).toFixed(1) +
         '" x2="' + (L + pw) + '" y2="' + Y(i).toFixed(1) + '"/>';
  }
  var ref = '<line class="ref" x1="' + X(N) + '" y1="' + Y(N) +
            '" x2="' + X(1) + '" y2="' + Y(1) + '"/>';

  var ticks = "";
  [1, 4, 8, N].forEach(function(p){
    ticks += '<text class="ax" x="' + X(p).toFixed(1) + '" y="' + (T + ph + 10) +
             '" text-anchor="middle">' + p + '</text>' +
             '<text class="ax" x="' + (L - 5) + '" y="' + (Y(p) + 2.5).toFixed(1) +
             '" text-anchor="end">' + p + '</text>';
  });
  var axl = '<text class="axl" x="' + (L + pw / 2) + '" y="' + (H - 3) +
            '" text-anchor="middle">Jack&rsquo;s rank &rarr;</text>' +
            '<text class="axl" transform="translate(7,' + (T + ph / 2) +
            ') rotate(-90)" text-anchor="middle">Olly&rsquo;s rankings &rarr;</text>';

  var pts = d.rows.map(function(r){
    var x = X(r.jack).toFixed(1), y = Y(r.mine).toFixed(1);
    var money = (r.ev >= 0 ? "+$" : "-$") + Math.abs(Math.round(r.ev));
    var tip = r.who + " — Jack " + r.jack + ", Olly " + r.mine +
              " (" + money + ")";
    return '<g><title>' + esc(tip) + '</title>' +
           '<text class="em" x="' + x + '" y="' + y + '">' + r.emoji + '</text></g>';
  }).join("");

  return '<svg class="agree" viewBox="0 0 ' + W + ' ' + H +
         '" role="img">' + g + ref + ticks + axl + pts + '</svg>';
}

function agreeTable(d){
  var r = d.rows.slice().sort(function(a, b){ return a.mine - b.mine; });
  return '<table><thead><tr><th>team</th><th>Jack</th><th>Olly</th>' +
    '<th>gap</th></tr></thead><tbody>' + r.map(function(t){
      return '<tr><td>' + t.emoji + ' ' + esc(t.who) + '</td><td>' + t.jack +
             '</td><td>' + t.mine + '</td><td>' + (t.gap > 0 ? "+" : "") + t.gap +
             '</td></tr>';
    }).join("") + '</tbody></table>';
}

/* ---- points for, points against ------------------------------------------
   What a team has DONE against what it has been SHOWN, a week at a time. The
   diagonal is break-even, so above it you outscore your opponents and below it
   you do not, and the distance from it is the season in one number.

   Both axes are deliberately drawn on the SAME domain. That is the only thing
   that makes the diagonal mean anything: squeeze the vertical range to fit the
   points-for spread and the 45-degree line stops being break-even and becomes
   decoration. It costs some vertical separation and it is worth it.

   Position and colour are not the same variable, which is why both earn a
   channel here. Position is what a team has scored and allowed -- how well it
   has actually played. Colour and size are its record -- what the schedule paid
   it for that. The teams worth looking at are the ones where those two
   disagree: Gypsy sits third in the league for points and carries a losing
   record, which is not a flaw in the chart, it is the point of it. The subtitle
   counts them. Area (not radius) carries the wins, so r goes as the square root.
*/
function bubRows(params){
  var ab = {}, rows = {}, out = [];
  (params.teams || []).forEach(function(t){ ab[t.team_id] = t; });
  /* The league's own name for each owner, same source and same substring match
     as Jack vs Olly: the emoji table carries surnames, ESPN carries full names.
     A team with no emoji keeps its abbreviation rather than vanishing. */
  var emo = {}, own = (COMMISH && COMMISH.owners) || {};
  for(var e in own){
    var sur = String(own[e]).toLowerCase();
    (params.teams || []).forEach(function(t){
      if(String(t.owner || "").toLowerCase().indexOf(sur) >= 0) emo[t.team_id] = e;
    });
  }
  (params.weeks || []).forEach(function(wk){
    if(wk.state !== "final") return;
    (wk.matchups || []).forEach(function(m){
      [[m.home, m.away, m.home_points, m.away_points],
       [m.away, m.home, m.away_points, m.home_points]].forEach(function(s){
        var id = s[0], mine = s[1 + 1], his = s[3];
        var r = rows[id] || (rows[id] = {id: id, pf: 0, pa: 0, g: 0, w: 0, l: 0, t: 0});
        r.pf += mine; r.pa += his; r.g += 1;
        if(mine > his) r.w += 1; else if(mine < his) r.l += 1; else r.t += 1;
      });
    });
  });
  for(var k in rows){
    var r = rows[k], t = ab[r.id];
    if(!t || !r.g) continue;
    out.push({abbrev: t.abbrev, emoji: emo[r.id] || "", name: t.name,
              team_id: t.team_id, g: r.g,
              w: r.w, l: r.l, t: r.t,
              pf: r.pf / r.g, pa: r.pa / r.g, diff: (r.pf - r.pa) / r.g});
  }
  return out.length >= 2 ? out : null;
}

/* A record the points do not justify: outscored and winning, or outscoring and
   losing. Ties count as half a win, so .500 is the line on both sides. */
function bubOdd(r){
  var winning = (r.w + 0.5 * r.t) > r.g / 2, losing = (r.w + 0.5 * r.t) < r.g / 2;
  return (r.diff > 0 && losing) || (r.diff < 0 && winning);
}

function bubChart(rows){
  var W = 240, H = 232, L = 30, T = 12, R = 10, B = 28;
  var pw = W - L - R, ph = H - T - B;
  var vals = [];
  rows.forEach(function(r){ vals.push(r.pf, r.pa); });
  var lo = Math.floor((Math.min.apply(null, vals) - 4) / 5) * 5;
  var hi = Math.ceil((Math.max.apply(null, vals) + 4) / 5) * 5;
  function X(v){ return L + pw * (v - lo) / (hi - lo); }
  function Y(v){ return T + ph - ph * (v - lo) / (hi - lo); }
  var maxW = Math.max.apply(null, rows.map(function(r){ return r.w; })) || 1;
  /* Radius, not area, goes with the wins. Area is the honest encoding for a
     magnitude and it is what this drew first, but across a 2-to-8 range it
     compresses the ends into near-identical discs -- the chart stopped saying
     anything the colour was not already saying. Diameter exaggerates, on
     purpose, and the count is in every tooltip and in the table. */
  function Rad(w){ return 2.0 + 11.0 * w / maxW; }

  var g = "", v;
  for(v = lo; v <= hi; v += 5){
    g += '<line class="gl" x1="' + X(v).toFixed(1) + '" y1="' + T +
         '" x2="' + X(v).toFixed(1) + '" y2="' + (T + ph) + '"/>' +
         '<line class="gl" x1="' + L + '" y1="' + Y(v).toFixed(1) +
         '" x2="' + (L + pw) + '" y2="' + Y(v).toFixed(1) + '"/>';
  }
  var ref = '<line class="ref" x1="' + X(lo) + '" y1="' + Y(lo) +
            '" x2="' + X(hi) + '" y2="' + Y(hi) + '"/>';
  var zone = '<text class="zone" x="' + (L + 4) + '" y="' + (T + 9) +
             '">outscoring</text>' +
             '<text class="zone" x="' + (L + pw - 4) + '" y="' + (T + ph - 4) +
             '" text-anchor="end">outscored</text>';

  var ticks = "";
  for(v = lo; v <= hi; v += 5){
    ticks += '<text class="ax" x="' + X(v).toFixed(1) + '" y="' + (T + ph + 10) +
             '" text-anchor="middle">' + v + '</text>' +
             '<text class="ax" x="' + (L - 4) + '" y="' + (Y(v) + 2.5).toFixed(1) +
             '" text-anchor="end">' + v + '</text>';
  }
  var axl = '<text class="axl" x="' + (L + pw / 2) + '" y="' + (H - 3) +
            '" text-anchor="middle">points against, per week &rarr;</text>' +
            '<text class="axl" transform="translate(7,' + (T + ph / 2) +
            ') rotate(-90)" text-anchor="middle">points for &rarr;</text>';

  /* Biggest first, so a small bubble is never buried under a large one -- and
     the PINNED team last of all, on top of everything, because the one bubble a
     reader came to find is the one they should never have to dig out of the
     pile. Pinned, not `is_us`: this page is shared, every owner reading it is
     looking for a different bubble, and is_us is false for all twelve in the
     published data anyway. Nothing moves if nobody has pinned a team. */
  var pts = rows.slice().sort(function(a, b){
    var am = MINE !== null && String(a.team_id) === String(MINE);
    var bm = MINE !== null && String(b.team_id) === String(MINE);
    if(am !== bm) return am ? 1 : -1;
    return b.w - a.w;
  }).map(function(r){
    var cls = (r.w + 0.5 * r.t) > r.g / 2 ? "win"
            : ((r.w + 0.5 * r.t) < r.g / 2 ? "lose" : "even");
    var rec = r.w + "-" + r.l + (r.t ? "-" + r.t : "");
    var tip = r.name + " (" + rec + ") — " + r.pf.toFixed(1) + " for, " +
              r.pa.toFixed(1) + " against, " +
              (r.diff >= 0 ? "+" : "") + r.diff.toFixed(1) + " a week" +
              (bubOdd(r) ? " · record does not match the points" : "");
    var cx = X(r.pa), cy = Y(r.pf), rad = Rad(r.w);
    /* The emoji IS the mark; it sizes with its bubble so a two-win disc is not
       swamped by its own glyph. A team without one falls back to the abbrev.

       Nothing is nudged. An earlier cut slid crowded glyphs clear of each other
       and it was plainly worse: in a five-team pile-up somebody has to travel a
       long way, and a mark sitting 25 units from its own circle has stopped
       describing a data point. Overlap here is not a drawing fault, it is the
       league -- five teams really are within three points of each other. Every
       glyph sits on its own coordinates, the rings show who is where, and the
       hover and the table carry the detail. Jack vs Olly settles it the same way.
    */
    var fs = Math.max(6.5, Math.min(13, rad * 1.25));
    var ty = cy;
    var mark = r.emoji
      ? '<text class="em" x="' + cx.toFixed(1) + '" y="' + ty.toFixed(1) +
        '" style="font-size:' + fs.toFixed(1) + 'px">' + r.emoji + '</text>'
      : '<text class="tag" x="' + cx.toFixed(1) + '" y="' + ty.toFixed(1) +
        '">' + esc(r.abbrev) + '</text>';
    return '<g><title>' + esc(tip) + '</title>' +
      '<circle class="dot ' + cls + '" cx="' + cx.toFixed(1) + '" cy="' +
        cy.toFixed(1) + '" r="' + rad.toFixed(1) + '"/>' + mark + '</g>';
  }).join("");

  return '<svg class="bub" viewBox="0 0 ' + W + ' ' + H + '" role="img">' +
         g + ref + zone + ticks + axl + pts + '</svg>';
}

function bubTable(rows){
  var r = rows.slice().sort(function(a, b){ return b.diff - a.diff; });
  return '<table><thead><tr><th>team</th><th>for</th><th>against</th>' +
    '<th>diff</th><th>record</th></tr></thead><tbody>' + r.map(function(t){
      return '<tr><td>' + (t.emoji ? t.emoji + " " : "") + esc(t.abbrev) +
        (bubOdd(t) ? " *" : "") + '</td><td>' +
        t.pf.toFixed(1) + '</td><td>' + t.pa.toFixed(1) + '</td><td>' +
        (t.diff >= 0 ? "+" : "") + t.diff.toFixed(1) + '</td><td>' +
        t.w + "-" + t.l + (t.t ? "-" + t.t : "") + '</td></tr>';
    }).join("") + '</tbody></table>';
}

function renderBub(params){
  var rows = bubRows(params);
  if(!rows) return;
  var odd = rows.filter(bubOdd).length;
  el("bub").innerHTML = bubChart(rows);
  el("bubtbl").innerHTML = bubTable(rows) +
    '<div class="bench-note">* record the points do not justify</div>';
  el("bubsub").textContent = rows[0].g + " weeks played · " + odd + " of " +
    rows.length + " have a record their points do not justify";
  el("bubpanel").hidden = false;
}

/* ---- playoff odds, today --------------------------------------------------
   The one number that actually moves on a Sunday. EV barely twitches for a team
   already out of the money, but its playoff odds swing all afternoon, so this
   plots the odds themselves against the clock.

   TODAY means the viewer's own midnight, not the server's: the tape is stamped
   in epoch seconds but it is read on a phone in Chicago, and a chart headed
   "today" that starts at 6pm because UTC says so is simply wrong.

   One line per team, all in one quiet ink, with the emoji at the right-hand end
   doing the identifying -- twelve categorical hues is more colours than anyone
   can hold, and the house palette only has eight that survive a CVD check. The
   PINNED team draws in amber over the top. A team that has not moved all day is
   still drawn: a flat line at 0 or 100 is information, and dropping it would
   quietly turn twelve teams into six.

   Resolution is whatever the tape has. The job asks GitHub for a run every
   fifteen minutes through the game windows and GitHub grants a fraction of
   them, so the subtitle states the sample count rather than implying a cadence
   nobody controls. Under two points today there is no line to draw and the
   panel says so instead of inventing one. */
function oddsToday(){
  var at = hist.at || [], from = new Date();
  from.setHours(0, 0, 0, 0);
  var t0 = Math.floor(from.getTime() / 1000);
  var idx = [];
  for(var i = 0; i < at.length; i++) if(at[i] >= t0) idx.push(i);
  if(idx.length < 2) return {n: idx.length, rows: null};

  var emo = {}, own = (COMMISH && COMMISH.owners) || {};
  for(var e in own){
    var sur = String(own[e]).toLowerCase();
    (params.teams || []).forEach(function(t){
      if(String(t.owner || "").toLowerCase().indexOf(sur) >= 0) emo[t.team_id] = e;
    });
  }
  /* The raw column, NOT series(): that helper maps every value through Number,
     and Number(null) is 0 -- so a reading taken before this series existed came
     back as a team on zero percent and the chart drew a cliff down to the floor
     that never happened. A gap has to stay a gap. */
  var raw = (hist.series || {}).playoffs || {};
  function at_(tid, i){
    var v = (raw[String(tid)] || [])[i];
    return (v === undefined || v === null || v === "") ? null : Number(v) * 100;
  }
  /* Drop the readings at the head of the day that predate the series, so the
     axis starts where the line does rather than at an empty midnight. */
  while(idx.length && !(params.teams || []).some(function(t){
    return at_(t.team_id, idx[0]) !== null;
  })) idx.shift();
  if(idx.length < 2) return {n: idx.length, rows: null};

  /* Merge the committed tape with what this browser has watched today. Both
     are readings of the same number; the tape's are shared and sparse, the
     local ones are dense and only ours. Sorted into one timeline, deduped
     where they land within half a minute of each other -- a push-triggered
     sweep and a browser tick can easily coincide, and two dots on top of each
     other would draw a kink that never happened. */
  var stamps = idx.map(function(i){ return {t: at[i], i: i, local: null}; });
  localOdds().forEach(function(row){
    var near = stamps.some(function(s2){ return Math.abs(s2.t - row[0]) < 30; });
    if(!near) stamps.push({t: row[0], i: null, local: row[1]});
  });
  stamps.sort(function(a2, b2){ return a2.t - b2.t; });
  if(stamps.length < 2) return {n: stamps.length, rows: null};

  function val(tid, sp){
    if(sp.i !== null) return at_(tid, sp.i);
    var v = sp.local[tid];
    return (v === undefined || v === null) ? null : Number(v) * 100;
  }

  var rows = [];
  (params.teams || []).forEach(function(t){
    var pts = stamps.map(function(sp){ return val(t.team_id, sp); });
    var got = pts.filter(function(v){ return v !== null; });
    if(got.length < 2) return;
    rows.push({id: t.team_id, abbrev: t.abbrev, emoji: emo[t.team_id] || "",
               name: t.name, pts: pts, last: got[got.length - 1], first: got[0],
               hi: Math.max.apply(null, got), lo: Math.min.apply(null, got)});
  });
  /* A team pinned at 0 or 100 all day is a flat line carrying one bit -- and by
     December there are five of them, stacking five emoji in one corner. They
     come out of the plot and go in a line underneath instead: still named,
     still counted, just not pretending to be a time series. */
  var settled = rows.filter(function(r){
    return (r.hi - r.lo) < 0.5 && (r.last <= 0.5 || r.last >= 99.5);
  });
  var live = rows.filter(function(r){ return settled.indexOf(r) < 0; });
  return {n: stamps.length, rows: live.length ? live : null, settled: settled,
          at: stamps.map(function(sp){ return sp.t; }),
          mine: stamps.filter(function(sp){ return sp.i === null; }).length};
}

function oddsChart(d){
  var W = 300, H = 150, L = 24, T = 10, R = 34, B = 20;
  var pw = W - L - R, ph = H - T - B;
  var n = d.at.length;
  function X(i){ return L + (n < 2 ? pw : pw * i / (n - 1)); }
  function Y(v){ return T + ph - ph * v / 100; }

  var g = "";
  [0, 25, 50, 75, 100].forEach(function(v){
    g += '<line class="gl" x1="' + L + '" y1="' + Y(v).toFixed(1) + '" x2="' +
         (L + pw) + '" y2="' + Y(v).toFixed(1) + '"/>' +
         '<text class="ax" x="' + (L - 4) + '" y="' + (Y(v) + 2.5).toFixed(1) +
         '" text-anchor="end">' + v + '</text>';
  });
  var clock = function(sec){
    return new Date(sec * 1000).toLocaleTimeString([], {hour: "numeric", minute: "2-digit"});
  };
  g += '<text class="ax" x="' + L + '" y="' + (H - 6) + '">' + clock(d.at[0]) + '</text>' +
       '<text class="ax" x="' + (L + pw) + '" y="' + (H - 6) +
       '" text-anchor="end">' + clock(d.at[n - 1]) + '</text>';

  /* Pinned team last, so its amber line is drawn over the quiet ones. */
  var ordered = d.rows.slice().sort(function(a, b){
    var am = MINE !== null && String(a.id) === String(MINE);
    var bm = MINE !== null && String(b.id) === String(MINE);
    return am === bm ? 0 : (am ? 1 : -1);
  });
  var lines = ordered.map(function(r){
    var mine = MINE !== null && String(r.id) === String(MINE);
    var dpath = "", pen = false;
    r.pts.forEach(function(v, i){
      if(v === null){ pen = false; return; }
      dpath += (pen ? "L" : "M") + X(i).toFixed(1) + " " + Y(v).toFixed(1) + " ";
      pen = true;
    });
    var tip = r.name + " \u2014 " + Math.round(r.first) + "% to " +
              Math.round(r.last) + "% today";
    return '<g><title>' + esc(tip) + '</title>' +
      '<path class="ol' + (mine ? " me" : "") + '" d="' + dpath.trim() + '"/>' +
      '<text class="oe" x="' + (L + pw + 4) + '" y="' + Y(r.last).toFixed(1) +
      '">' + (r.emoji || esc(r.abbrev)) + '</text></g>';
  }).join("");

  return '<svg class="odds" viewBox="0 0 ' + W + ' ' + H + '" role="img">' +
         g + lines + '</svg>';
}

function renderOdds(){
  var d = oddsToday();
  if(!d.rows){
    el("odds").innerHTML = '<div class="pt-mono-label">' +
      (d.n ? "Only one reading so far today \u2014 a line needs two." :
             "No readings yet today. The first run of the day starts the line.") +
      "</div>";
    el("oddssub").textContent = "";
    el("oddspanel").hidden = false;
    return;
  }
  var movers = d.rows.filter(function(r){ return Math.abs(r.last - r.first) >= 1; }).length;
  var out = (d.settled || []).filter(function(r){ return r.last <= 0.5; });
  var inn = (d.settled || []).filter(function(r){ return r.last >= 99.5; });
  var note = "";
  if(out.length) note += '<span>Out: ' + out.map(function(r){
    return r.emoji || esc(r.abbrev); }).join(" ") + "</span>";
  if(inn.length) note += '<span>In: ' + inn.map(function(r){
    return r.emoji || esc(r.abbrev); }).join(" ") + "</span>";
  el("odds").innerHTML = oddsChart(d) +
    (note ? '<div class="oddsnote">' + note + "</div>" : "");
  el("oddssub").textContent = d.n + " reading" + (d.n === 1 ? "" : "s") +
    " today" + (d.mine ? " (" + d.mine + " watched on this device)" : "") +
    " \u00b7 " + movers + " of " + d.rows.length + " moved a point or more";
  el("oddspanel").hidden = false;
}

/* ---- the path ------------------------------------------------------------
   Every team's week, reduced to the only two numbers that matter: what the
   playoff odds become if they win, and what they become if they lose. Both come
   straight out of the same 15,000 seasons the money table uses -- `stakes` is
   the sim re-read conditioned on this week's result, so nothing here is a rule
   anyone typed in. The bar spans lose-to-win, so its LENGTH is how much the
   week matters and a team with nothing at stake draws nothing.

   Live by construction: paint() runs on every refresh, sixty seconds apart
   while a week is on, so these redraw as the games go. */
/* The tag reads the SAME rounded numbers the columns print. Deriving it from
   the raw probability instead let a team show "win 100%" beside "WIN + HELP",
   because 0.998 rounds up in the column and fails a 0.999 test in the tag. */
/* Green means locked in, red means eliminated, and everything in between is
   left plain. Tinting the middle would be the chart lying about its own
   precision: 44% and 65% are both "it depends on Sunday". */
function oddsTint(x){
  if(x >= 0.995) return "win";
  if(x <= 0.005) return "lose";
  return "now";
}

function pathTag(p, w, l){
  var rp = Math.round(p * 100), rw = Math.round(w * 100), rl = Math.round(l * 100);
  if(rp === 100) return ["IN", "in", "IN"];
  if(rp === 0 && rw === 0) return ["OUT", "out", "OUT"];
  if(rw === 100) return [rl > 0 ? "WIN = IN" : "MUST WIN", "win", "WIN"];
  return ["WIN + HELP", "help", "HELP"];
}

function renderPaths(result){
  var rows = (result.teams || []).slice().filter(function(t){ return t.stakes; });
  if(!rows.length){ el("paths").innerHTML = ""; return; }
  var wk = rows[0].stakes.week;
  var opp = {};
  (params.weeks || []).forEach(function(W){
    if(W.week !== wk) return;
    (W.matchups || []).forEach(function(m){ opp[m.home] = m.away; opp[m.away] = m.home; });
  });
  var ab = {};
  (params.teams || []).forEach(function(t){ ab[t.team_id] = t.abbrev; });
  var emo = {}, own = (COMMISH && COMMISH.owners) || {};
  for(var e in own){
    var sur = String(own[e]).toLowerCase();
    (params.teams || []).forEach(function(t){
      if(String(t.owner || "").toLowerCase().indexOf(sur) >= 0) emo[t.team_id] = e;
    });
  }
  rows.sort(function(a, b){ return b.p_playoffs - a.p_playoffs; });
  var body = rows.map(function(t){
    var w = t.stakes.playoffs_win, l = t.stakes.playoffs_lose;
    var lo = Math.min(w, l) * 100, hi = Math.max(w, l) * 100;
    var tag = pathTag(t.p_playoffs, w, l);
    var mine = MINE !== null && String(t.team_id) === String(MINE);
    return '<tr class="pw' + (mine ? " me" : "") + '">' +
      '<td class="who">' + (emo[t.team_id] ? '<span class="e">' + emo[t.team_id] + '</span>' : "") +
        '<b>' + esc(t.abbrev) + '</b></td>' +
      '<td class="opp">v ' + esc(ab[opp[t.team_id]] || "\u2014") + '</td>' +
      '<td class="pt-num now">' + Math.round(t.p_playoffs * 100) + '%</td>' +
      '<td class="pbar"><span class="trk">' +
        '<span class="rng" style="left:' + lo.toFixed(1) + '%;width:' +
          Math.max(hi - lo, 0.8).toFixed(1) + '%"></span>' +
        '<span class="pin" style="left:' + (t.p_playoffs * 100).toFixed(1) + '%"></span>' +
      '</span></td>' +
      '<td class="pt-num ' + oddsTint(w) + '">' + Math.round(w * 100) + '%</td>' +
      '<td class="pt-num ' + oddsTint(l) + '">' + Math.round(l * 100) + '%</td>' +
      '<td class="tag"><span class="' + tag[1] + '">' +
        '<i class="lg">' + tag[0] + '</i><i class="sm">' + tag[2] + '</i>' +
      '</span></td></tr>';
  }).join("");
  el("paths").innerHTML =
    '<table class="pt-table pwtbl"><thead><tr><th>team</th><th>wk ' + wk + '</th>' +
    '<th class="pt-num">now</th><th>if lose &rarr; if win</th>' +
    '<th class="pt-num">win</th><th class="pt-num">lose</th><th></th>' +
    '</tr></thead><tbody>' + body + '</tbody></table>';
}

/* ---- run it yourself ------------------------------------------------------
   The table above gives the odds. This answers the question that always comes
   next: fine, but HOW. Six games, twelve scores, and the bylaws' seeding rule
   applied exactly as section 5 writes it -- four best records, points scored
   breaks the tie. Change a number, watch the bracket move.

   The input is SCORES, not winners, and that is the whole point. Pick the
   winners of all six games this week and you still have not answered it: four
   teams can finish 8-6, and the last seat is then decided on total points, not
   on anything anybody won. A winner-only calculator cannot express that, which
   in this particular week means it would be wrong more often than right. Give
   it scores and both halves of the rule fall out of the same numbers.

   Prefilled from the model's own projections, and from the live score once a
   game is under way, so the starting position is always the real one. It
   follows the refresh until the moment somebody edits a cell -- after that the
   numbers are theirs and the page stops overwriting them. */
function emojiMap(){
  var emo = {}, own = (COMMISH && COMMISH.owners) || {};
  for(var e in own){
    var sur = String(own[e]).toLowerCase();
    (params.teams || []).forEach(function(t){
      if(String(t.owner || "").toLowerCase().indexOf(sur) >= 0) emo[t.team_id] = e;
    });
  }
  return emo;
}

var CALC = { sc: null, proj: null, wk: null, dirty: false, wired: false };

function calcGames(wk){
  return (window.EVSim && EVSim.weekOdds(params, wk)) || [];
}

/* record and points carried in from every week already in the books */
function calcBase(wk){
  var W = {}, PF = {};
  (params.teams || []).forEach(function(t){ W[t.team_id] = 0; PF[t.team_id] = 0; });
  (params.weeks || []).forEach(function(w){
    if(w.week >= wk || w.state !== "final") return;
    (w.matchups || []).forEach(function(m){
      PF[m.home] += m.home_points; PF[m.away] += m.away_points;
      if(m.home_points > m.away_points) W[m.home] += 1;
      else if(m.away_points > m.home_points) W[m.away] += 1;
      else { W[m.home] += 0.5; W[m.away] += 0.5; }
    });
  });
  return { W: W, PF: PF };
}

function calcDefaults(games){
  var sc = {};
  games.forEach(function(m){
    ["home", "away"].forEach(function(side){
      var v = m[side + "_proj"];
      if(v === undefined || v === null) v = m[side + "_points"] || 0;
      sc[m[side]] = Math.round(v * 10) / 10;
    });
  });
  return sc;
}

function calcStand(wk, games){
  var base = calcBase(wk), W = {}, PF = {}, k;
  for(k in base.W){ W[k] = base.W[k]; PF[k] = base.PF[k]; }
  games.forEach(function(m){
    var h = CALC.sc[m.home], a = CALC.sc[m.away];
    PF[m.home] += h; PF[m.away] += a;
    if(h > a) W[m.home] += 1;
    else if(a > h) W[m.away] += 1;
    else { W[m.home] += 0.5; W[m.away] += 0.5; }
  });
  var rows = (params.teams || []).map(function(t){
    return { id: t.team_id, ab: t.abbrev, w: W[t.team_id], pf: PF[t.team_id] };
  });
  rows.sort(function(x, y){ return (y.w - x.w) || (y.pf - x.pf); });
  return rows;
}

function fmtW(w){ return (w % 1) ? w.toFixed(1) : String(w); }

/* Sixty either way, not forty: the scenario people actually want to dial up
   is the blowout that drags a team over the points tiebreak, and PAE needed
   about +60 on his projection to pass DABR. A slider that cannot reach the
   question is not worth the pixels. */
var CALC_SPAN = 60;

/* Every slider is CENTRED on that team's projection rather than sharing one
   league-wide scale, so the thumb's position is the only thing it needs to
   say: left of centre is a team you are marking down, right of centre is one
   you are marking up, and how far is how much. On a shared 60-180 scale a
   thumb at the same place meant nothing in particular, and two teams drawn
   level could be ten points apart in what you were actually claiming. */
function calcRange(id, proj){
  var sc = CALC.sc[id];
  return { lo: Math.min(proj - CALC_SPAN, sc), hi: Math.max(proj + CALC_SPAN, sc) };
}

function calcTrack(id, proj){
  var r = calcRange(id, proj);
  var pc = (proj - r.lo) / (r.hi - r.lo) * 100;
  return "background:linear-gradient(90deg,var(--grid) 0 calc(" + pc.toFixed(1) +
    "% - 1px),var(--text-muted) calc(" + pc.toFixed(1) + "% - 1px) calc(" +
    pc.toFixed(1) + "% + 1px),var(--grid) calc(" + pc.toFixed(1) + "% + 1px) 100%)";
}

/* the number, plus what you have added to or taken off the model */
function calcVal(id){
  var proj = CALC.proj[id], sc = CALC.sc[id], d = sc - proj;
  return sc.toFixed(1) + (Math.abs(d) < 0.05 ? "" :
    '<i class="dl">' + (d > 0 ? "+" : "\u2212") + Math.abs(d).toFixed(1) + "</i>");
}

function calcSide(m, side, emo, win){
  var id = m[side], ab = {};
  (params.teams || []).forEach(function(t){ ab[t.team_id] = t.abbrev; });
  var proj = CALC.proj[id], r = calcRange(id, proj);
  return '<div class="cs' + (win ? " w" : "") + '" data-team="' + id + '">' +
    '<div class="top"><span class="who">' + (emo[id] || "") +
      "<b>" + esc(ab[id]) + "</b></span>" +
      '<span class="val" data-val="' + id + '">' + calcVal(id) + "</span></div>" +
    '<input type="range" min="' + r.lo + '" max="' + r.hi + '" step="0.5" ' +
      'aria-label="' + esc(ab[id]) + ' points" data-sc="' + id + '" value="' +
      CALC.sc[id] + '" style="' + calcTrack(id, proj) + '">' +
    "</div>";
}

function renderCalc(){
  var wk = (window.EVSim && EVSim.currentWeek(params.weeks || [])) || null;
  var games = wk ? calcGames(wk) : [];
  if(!games.length){ el("calcpanel").hidden = true; return; }
  CALC.proj = calcDefaults(games);
  if(!CALC.sc || CALC.wk !== wk || !CALC.dirty){
    CALC.sc = calcDefaults(games); CALC.wk = wk;
  }
  var emo = emojiMap(), base = calcBase(wk);
  games = games.slice().sort(function(x, y){     /* the games that decide it first */
    return (base.W[y.home] + base.W[y.away]) - (base.W[x.home] + base.W[x.away]);
  });
  el("calcgames").innerHTML = games.map(function(m){
    var h = CALC.sc[m.home], a = CALC.sc[m.away];
    return '<div class="gm">' + calcSide(m, "home", emo, h > a) +
      calcSide(m, "away", emo, a > h) + "</div>";
  }).join("");
  el("calcsub").textContent = "week " + wk;
  if(!CALC.wired){
    CALC.wired = true;
    el("calcgames").addEventListener("click", function(ev){
      var who = ev.target.closest && ev.target.closest(".who");
      if(!who) return;
      var row = who.closest(".cs");
      if(!row) return;
      var me = Number(row.getAttribute("data-team"));
      var g = calcGames(CALC.wk).filter(function(m){
        return m.home === me || m.away === me; })[0];
      if(!g) return;
      var other = g.home === me ? g.away : g.home;
      if(CALC.sc[me] <= CALC.sc[other]){            /* click a side to win it */
        var t = CALC.sc[me]; CALC.sc[me] = CALC.sc[other]; CALC.sc[other] = t;
      }
      CALC.dirty = true; renderCalc();
    });
    el("calcgames").addEventListener("input", function(ev){
      var id = ev.target && ev.target.getAttribute && ev.target.getAttribute("data-sc");
      if(!id) return;
      var v = parseFloat(ev.target.value);
      CALC.sc[Number(id)] = isNaN(v) ? 0 : v;
      var out = el("calcgames").querySelector('[data-val="' + id + '"]');
      if(out) out.innerHTML = calcVal(Number(id));
      CALC.dirty = true; calcPaint(); calcMarkWinners();
      el("calchint").textContent = "your numbers";
    });
    el("calcreset").addEventListener("click", function(){
      CALC.dirty = false; renderCalc();
    });
  }
  el("calchint").textContent = CALC.dirty ? "your numbers" : "model projections";
  calcPaint();
  el("calcpanel").hidden = false;
}

/* repaint only the won/lost highlight, so typing never rebuilds the input
   the cursor is sitting in */
function calcMarkWinners(){
  calcGames(CALC.wk).forEach(function(m){
    [[m.home, m.away], [m.away, m.home]].forEach(function(pair){
      var cs = el("calcgames").querySelector('.cs[data-team="' + pair[0] + '"]');
      if(cs) cs.className = "cs" + (CALC.sc[pair[0]] > CALC.sc[pair[1]] ? " w" : "");
    });
  });
}

function calcPaint(){
  var games = calcGames(CALC.wk);
  if(!games.length) return;
  var rows = calcStand(CALC.wk, games), emo = emojiMap();
  var body = rows.map(function(r, i){
    var inn = i < 4, mine = MINE !== null && String(r.id) === String(MINE);
    return '<tr class="' + (inn ? "in" : "") + (mine ? " me" : "") +
      (i === 3 ? " cut" : "") + '">' +
      '<td class="sd">' + (i + 1) + "</td>" +
      '<td class="ab">' + (emo[r.id] ? '<span class="e">' + emo[r.id] + "</span> " : "") +
        "<b>" + esc(r.ab) + "</b></td>" +
      '<td class="pt-num">' + fmtW(r.w) + "-" + fmtW(CALC.wk - r.w) + "</td>" +
      '<td class="pt-num">' + r.pf.toFixed(1) + "</td>" +
      '<td class="pt-num">' + (inn ? "IN" : "") + "</td></tr>";
  }).join("");
  var note = "";
  if(rows.length > 4 && rows[3].w === rows[4].w){
    var tied = rows.filter(function(r){ return r.w === rows[3].w; });
    note = '<div class="note">' + tied.length + " teams finish " + fmtW(rows[3].w) +
      "-" + fmtW(CALC.wk - rows[3].w) + " \u2014 last seat on points: <b>" +
      esc(rows[3].ab) + " " + rows[3].pf.toFixed(1) + "</b> over " +
      esc(rows[4].ab) + " " + rows[4].pf.toFixed(1) + ", by " +
      (rows[3].pf - rows[4].pf).toFixed(1) + ".</div>";
  }
  el("calcout").innerHTML =
    '<div class="rule">four best records make it \u2014 points scored breaks ' +
    'every tie (bylaws \u00a75)</div>' +
    '<table class="pt-table"><thead><tr><th class="sd"></th><th>team</th>' +
    '<th class="pt-num">rec</th><th class="pt-num">points</th>' +
    '<th class="pt-num"></th></tr></thead><tbody>' + body + "</tbody></table>" + note;
}

/* ---- close games ----------------------------------------------------------
   A one-score fantasy week is close to a coin flip -- neither manager controls
   which of nine players happens to clear his projection by two points on the
   Sunday -- so a record built out of them is the least repeatable thing on this
   page. That is the whole reason to break it out: a team well over .500 in coin
   flips has been paid for variance, and the page should say so rather than file
   it under strength.

   Three thresholds because there is no natural one. Under five is a single
   score; under ten is still a drive. The toggle exists so nobody has to take
   the author's word for where the line sits -- if a team's story survives at
   only one setting, it was never a story. */
var CLOSE_BANDS = [5, 7, 10];
var closeBand = 7;

function closeRows(params, band){
  var ab = {}, rows = {}, out = [];
  (params.teams || []).forEach(function(t){ ab[t.team_id] = t; });
  var emo = {}, own = (COMMISH && COMMISH.owners) || {};
  for(var e in own){
    var sur = String(own[e]).toLowerCase();
    (params.teams || []).forEach(function(t){
      if(String(t.owner || "").toLowerCase().indexOf(sur) >= 0) emo[t.team_id] = e;
    });
  }
  (params.weeks || []).forEach(function(wk){
    if(wk.state !== "final") return;
    (wk.matchups || []).forEach(function(m){
      var margin = Math.abs(m.home_points - m.away_points);
      [[m.home, m.home_points, m.away_points],
       [m.away, m.away_points, m.home_points]].forEach(function(sd){
        var r = rows[sd[0]] || (rows[sd[0]] = {id: sd[0], w: 0, l: 0, t: 0,
                                               aw: 0, al: 0, at: 0});
        if(sd[1] > sd[2]) r.aw += 1; else if(sd[1] < sd[2]) r.al += 1; else r.at += 1;
        if(margin >= band) return;
        if(sd[1] > sd[2]) r.w += 1; else if(sd[1] < sd[2]) r.l += 1; else r.t += 1;
      });
    });
  });
  for(var k in rows){
    var r = rows[k], t = ab[r.id];
    if(!t) continue;
    var n = r.w + r.l + r.t;
    out.push({abbrev: t.abbrev, emoji: emo[r.id] || "", name: t.name,
              team_id: t.team_id, w: r.w, l: r.l, t: r.t, n: n,
              aw: r.aw, al: r.al, at: r.at,
              rate: n ? (r.w + 0.5 * r.t) / n : null});
  }
  /* Most coin flips won first; a team with none of them sorts last rather than
     sharing the top with an unbeaten 1-0. */
  out.sort(function(a, b){
    if(!a.n !== !b.n) return a.n ? -1 : 1;
    if(b.rate !== a.rate) return (b.rate || 0) - (a.rate || 0);
    return b.n - a.n;
  });
  return out;
}

function closeChart(rows, band){
  var most = Math.max.apply(null, rows.map(function(r){ return r.n; })) || 1;
  var body = rows.map(function(r){
    var rec = r.w + "-" + r.l + (r.t ? "-" + r.t : "");
    var all = r.aw + "-" + r.al + (r.at ? "-" + r.at : "");
    var cls = r.n === 0 ? "even"
            : (r.rate > 0.5 ? "win" : (r.rate < 0.5 ? "lose" : "even"));
    /* The bar is how MANY of his games were coin flips, split win then loss.
       The record alone cannot tell 1-0 from 5-0, and those are different
       seasons: one is noise, the other is most of a playoff place. */
    var wpc = 100 * r.w / most, lpc = 100 * r.l / most, tpc = 100 * r.t / most;
    return '<tr class="cg ' + cls + '"><td class="who">' +
      (r.emoji ? '<span class="e">' + r.emoji + '</span>' : "") +
      '<b>' + esc(r.abbrev) + '</b></td>' +
      '<td class="pt-num rec">' +
        (r.n ? rec : '<span class="none">none</span>') + '</td>' +
      '<td class="cgbar"><span class="bw">' + [[wpc, "w"], [tpc, "tt"], [lpc, "l"]]
        .filter(function(sg){ return sg[0] > 0; })
        .map(function(sg){
          return '<span class="' + sg[1] + '" style="width:' +
                 sg[0].toFixed(1) + '%"></span>';
        }).join("") + '</span></td>' +
      '<td class="pt-num share">' +
        (r.n ? Math.round(100 * r.rate) + "%" : "\u2014") + '</td>' +
      '<td class="pt-num all">' + all + '</td></tr>';
  }).join("");
  var btns = '<div class="rng">' + CLOSE_BANDS.map(function(bd){
    return '<button type="button" class="rb cb' + (bd === band ? " on" : "") +
      '" data-band="' + bd + '">under ' + bd + "</button>";
  }).join("") + "</div>";
  return btns + '<table class="pt-table cgtbl"><thead><tr><th>team</th>' +
    '<th class="pt-num">close</th><th>games</th>' +
    '<th class="pt-num">win%</th><th class="pt-num">overall</th></tr></thead>' +
    '<tbody>' + body + '</tbody></table>';
}

function renderClose(params){
  var rows = closeRows(params, closeBand);
  if(!rows.length) return;
  var played = rows.reduce(function(a, r){ return a + r.n; }, 0) / 2;
  var weeks = rows[0].aw + rows[0].al + rows[0].at;
  el("close").innerHTML = closeChart(rows, closeBand);
  el("closesub").textContent = played + " of " + (weeks * 6) +
    " games decided by under " + closeBand;
  el("closepanel").hidden = false;
}

function renderAgree(result){
  var d = agreeRows(result, COMMISH);
  if(!d) return;
  var apart = d.rows.filter(function(r){ return Math.abs(r.gap) > AGREE_BAND; }).length;
  el("agree").innerHTML = agreeChart(d);
  el("agreetbl").innerHTML = agreeTable(d);
  el("agreesub").textContent = d.label + " — " + apart + " of " + d.rows.length +
    " more than " + AGREE_BAND + " place apart" +
    (d.missed ? " · " + d.missed + " unmatched" : "");
  el("agreepanel").hidden = false;
}

/* ---- benchwarmer rankings -------------------------------------------------
   How good is each team's bench, measured the only way a bench can honestly be
   measured: what it is worth OVER THE WIRE. A benchwarmer you could replace
   with a free agent this afternoon is not depth, however famous he is, and
   counting raw bench points would just reward hoarding.

   The catch, and the reason the Sit column exists. This ranks whoever is
   ACTUALLY benched, and ESPN carries last week's lineup forward until a manager
   sets the new one -- so a bench can hold Christian McCaffrey and Justin
   Jefferson at the same time. That is not a deep roster, it is a man who has
   not opened the app. Sit counts the benched players who out-project somebody
   their own manager is starting, so the table says which kind of bench you are
   looking at instead of quietly ranking negligence as strength. */
function benchRows(params){
  var teams = (params && params.teams) || [];
  var rows = teams.map(function(t){
    var b = t.bench || [];
    var depth = 0, sit = 0;
    b.forEach(function(x){ depth += x.over || 0; if(x.sit) sit++; });
    return {t: t, depth: depth, sit: sit, best: b.length ? b[0] : null, n: b.length};
  }).filter(function(r){ return r.n; });
  rows.sort(function(a, b){ return b.depth - a.depth; });
  return rows;
}

function renderBench(params){
  var rows = benchRows(params);
  if(!rows.length) return;                       /* no bench line -> stay hidden */
  el("bench").innerHTML = rows.map(function(r, i){
    var best = r.best
      /* Surname only -- the full name truncated to "Rhamondr..." in every row
         at phone width, which is worse than no first name at all. */
      ? '<span class="who" title="' + esc(r.best.name) + '"><b>' +
        esc(shortName(r.best.name)) + '</b> ' + esc(r.best.pos) +
        ' +' + r.best.over.toFixed(1) + '</span>'
      : '<span class="who">&mdash;</span>';
    return '<tr' + (r.t.is_us ? ' class="us"' : '') +
      '><td class="rk">' + (i + 1) + '</td>' +
      '<td class="tm">' + esc(r.t.abbrev || shortName(r.t.owner)) + '</td>' +
      '<td class="pt-num">' + r.depth.toFixed(1) + '</td>' +
      '<td class="pt-num sit' + (r.sit ? '' : ' none') + '">' + r.sit + '</td>' +
      '<td>' + best + '</td></tr>';
  }).join("");

  var lv = ((params.model || {}).bench_line || {}).levels || {};
  var bar = Object.keys(lv).sort().map(function(k){
    return k + " " + lv[k].toFixed(1);
  }).join(" &middot; ");
  var sitting = rows.reduce(function(a, r){ return a + r.sit; }, 0);
  el("benchsub").textContent = "points a week over the wire";
  el("benchnote").innerHTML =
    "Depth is what a bench adds <b>over the best free agent at the same position</b> " +
    "(this week: " + bar + ") &mdash; a player you could replace for nothing counts zero. " +
    "<b>Sit</b> is benched players out-projecting someone their own manager is starting; " +
    "there are " + sitting + " of them right now, so some of what looks like depth is a " +
    "lineup nobody has set.";
  el("benchpanel").hidden = false;
}

function renderCommishRows(){
  var html = commishRows(COMMISH);
  if(!html) return;                              /* no postings yet -> stay hidden */
  el("crows").innerHTML = html;
  el("crowspanel").hidden = false;
}

function restoreRows(){
  Array.prototype.forEach.call(document.querySelectorAll("tr.detail"), function(d){
    d.hidden = !openRows[d.getAttribute("data-for")];
  });
}

function heroTeam(teams){
  if (MINE) {
    var mine = teams.filter(function(t){ return String(t.team_id) === MINE; })[0];
    if (mine) return mine;
  }
  return teams[rotateAt % teams.length];
}

/* Quiet by design: only when a full day of live tape exists and the number
   actually moved a dollar. Sits next to the week delta, never replaces it. */
function heroDay(tid){
  var x = changeOver(tid, 86400);
  if(!x || x.short || Math.abs(x.d) < 1) return "";
  return ' · <span class="' + (x.d >= 0 ? "pt-up" : "pt-down") + '">' +
         fmtUsd(x.d) + ' 24h</span>';
}

var RANGE_LABEL = {"6H": "last 6 hours", "1D": "last 24 hours",
                   "1W": "last week", "ALL": "season to date"};

/* Reads the selected range, so tapping 1H / 1D / 1W / ALL re-answers the
   question for that window rather than always reporting the day. */
function rangeCallout(tid){
  var secs = null;
  RANGES.forEach(function(pr){ if(pr[0] === chartRange) secs = pr[1]; });
  var x = changeOver(tid, secs);
  if(!x) return '<div class="d24">not enough tape in this window</div>';
  var lab = x.short ? "last " + x.hours + "h of tape" : RANGE_LABEL[chartRange];
  if(Math.abs(x.d) < 1) return '<div class="d24">' + lab + ' <b>unchanged</b></div>';
  return '<div class="d24">' + lab + ' <b class="' + signCls(x.d) + '">' +
         fmtUsd(x.d) + "</b></div>";
}

function paintHero(teams){
  var t = heroTeam(teams);
  var swing = baseline ? t.ev_usd - byId(baseline, t.team_id).ev_usd
                       : sinceWeekStart(t.team_id);
  var swingLabel = baseline ? "today" : "this week";
  var names = {}; params.teams.forEach(function(x){ names[x.team_id] = x.abbrev; });
  var opp = opponentOf(t.team_id);

  el("hero").innerHTML =
    '<div class="who"><span class="nm">' + esc(t.name) + " \u00b7 " + esc(t.owner) + "</span>" +
      '<span class="pick" id="pickbtn">' + (MINE ? "change" : "this is me") + "</span></div>" +
    '<div class="money' + (t.ev_usd < 0 ? " neg" : "") + '">' + fmtUsd(t.ev_usd) + '</div>' +
    '<div class="swing">expected winnings' +
      (swing === null || Math.abs(swing) < 1 ? "" : ' \u00b7 <span class="' +
        (swing >= 0 ? "pt-up" : "pt-down") + '">' + fmtUsd(swing) + " " + swingLabel + "</span>") +
      heroDay(t.team_id) +
      (MINE ? "" : ' \u00b7 <span class="pt-mono-label">tap a row to pin your team</span>') + '</div>' +
    '<div class="chips">' +
      chip("champ", pct(t.p_champ), "good") + chip("in the money", pct(t.p_money), "good") +
      chip("playoffs", pct(t.p_playoffs), "") + chip("plaque", pct(t.p_shame), "bad") +
    '</div>' +
    (t.stakes ? stakesBlock(t, opp ? names[opp] : "") : "");

  var btn = el("pickbtn");
  if (btn) btn.onclick = function(e){
    e.stopPropagation();
    pickTeam(MINE ? null : t.team_id);
  };
}

/* Both boxes hold a conditional EV -- what the season is worth IF this week goes
   that way -- not a delta. So either can be positive: a strong team can lose and
   stay in the money, a weak one can win and still be down a share. */
function signCls(n){ return n > 0 ? " pos" : n < 0 ? " neg" : ""; }

/* What Sunday is actually worth: the same seasons, split by who won this week. */
function stakesBlock(t, oppName){
  var s = t.stakes;
  return '<div class="stakes"><div class="lab">Week ' + s.week +
    (oppName ? " vs " + esc(oppName) : "") + " \u00b7 " + pct(s.p_win, 0) + " to win</div>" +
    '<div class="two">' +
      '<div class="side w"><span class="k">if win</span><span class="v' + signCls(s.ev_win) + '">' +
        fmtUsd(s.ev_win) +
        '</span><small>' + pct(s.playoffs_win, 0) + ' playoffs</small></div>' +
      '<div class="side l"><span class="k">if lose</span><span class="v' + signCls(s.ev_lose) + '">' +
        fmtUsd(s.ev_lose) +
        '</span><small>' + pct(s.playoffs_lose, 0) + ' playoffs</small></div>' +
    "</div></div>";
}

function opponentOf(teamId){
  var wk = params.weeks.filter(function(w){ return w.week === params.current_week; })[0];
  if (!wk) return null;
  var found = null;
  wk.matchups.forEach(function(m){
    if (m.home === teamId) found = m.away;
    if (m.away === teamId) found = m.home;
  });
  return found;
}

/* ---- the book ----------------------------------------------------------
   A probability is a price. These are FAIR odds — no juice, no hold — which is
   why the two sides of a game do not add to more than 100%: nobody is taking a
   rake here. Rounded the way a book rounds, coarser the longer the shot. */
function american(p){
  if(!(p > 0 && p < 1)) return "\u2014";
  var v = p >= 0.5 ? -100 * p / (1 - p) : 100 * (1 - p) / p;
  /* A fair price on a near-settled game runs to ten digits -- a 99.9997% side
     prices at -8,601,067,700, which is noise wearing the costume of precision.
     Real books stop quoting long before that, and so do we. */
  var CAP = 100000;
  if (Math.abs(v) > CAP) v = v < 0 ? -CAP : CAP;
  var step = Math.abs(v) >= 1000 ? 100 : (Math.abs(v) >= 300 ? 25 : 5);
  var r = Math.round(v / step) * step;
  if (r > -100 && r < 100) r = v < 0 ? -100 : 100;   /* no book prices inside even */
  return (r > 0 ? "+" : "") + r.toLocaleString();
}

function line(n){                       /* spreads and totals sit on the half point */
  var h = Math.round(n * 2) / 2;
  return (h > 0 ? "+" : "") + h.toFixed(1);
}

function bookRow(m, names){
  if (m.state === "final") return "";
  var margin = m.home_proj - m.away_proj;            /* + = home favoured */
  var fav = margin >= 0 ? m.home : m.away;
  var spread = line(-Math.abs(margin));
  var total = (Math.round((m.home_proj + m.away_proj) * 2) / 2).toFixed(1);
  return '<span class="book">' +
    "<span><b>" + esc(names[fav]) + "</b> " + spread + "</span>" +
    "<span><b>O/U</b> " + total + "</span>" +
    '<span class="ml">' + esc(names[m.away]) + " " + american(1 - m.p_home) + "</span>" +
    '<span class="ml">' + esc(names[m.home]) + " " + american(m.p_home) + "</span>" +
    "</span>";
}

function chip(k, v, cls){
  return '<div class="chip ' + cls + '"><span class="k">' + k + '</span><span class="v">' + v + "</span></div>";
}

/* Who gained and who bled since the last completed week — the league's tape,
   reduced to the two lines people actually repeat to each other. */
/* Movers keeps its own range, separate from the chart's: you may well want the
   season shape on one team's line while the board shows who moved in the last
   6 hours. Default is the day. */
var moverRange = "1D";

function paintMovers(teams){
  var secs = null;
  RANGES.forEach(function(pr){ if(pr[0] === moverRange) secs = pr[1]; });

  /* Nothing to toggle until the tape can difference at all -- better hidden than
     four dead buttons in week 1. */
  var usable = teams.some(function(t){ return changeOver(t.team_id, null) !== null; });
  if(!usable){ el("moverspanel").hidden = true; return; }

  var rows = [];
  teams.forEach(function(t){
    var x = changeOver(t.team_id, secs);
    if(x && Math.abs(x.d) >= 1) rows.push({t: t, d: x.d, short: x.short, hours: x.hours});
  });
  el("moversub").textContent = (rows.length && rows[0].short)
    ? "last " + rows[0].hours + "h of tape" : RANGE_LABEL[moverRange];

  var btns = '<div class="rng">' + RANGES.map(function(pr){
    return '<button type="button" class="rb mb' + (pr[0] === moverRange ? " on" : "") +
      '" data-mrange="' + pr[0] + '">' + pr[0] + "</button>";
  }).join("") + "</div>";

  el("moverspanel").hidden = false;
  if(!rows.length){
    el("movers").innerHTML = btns +
      '<div class="pt-mono-label">nothing moved a dollar in this window.</div>';
    return;
  }
  rows.sort(function(a, b){ return b.d - a.d; });
  var show = rows.slice(0, 3).concat(rows.slice(-3)).filter(function(r, i, arr){
    return arr.indexOf(r) === i;
  });
  el("moverspanel").hidden = false;
  el("movers").innerHTML = btns + show.map(function(r){
    return '<div class="m"><span class="tm">' + esc(r.t.abbrev) + '</span>' +
      '<span class="d ' + (r.d >= 0 ? "pt-up" : "pt-down") + '">' + fmtUsd(r.d) + "</span>" +
      '<span class="why">' + pct(r.t.p_playoffs, 0) + " playoffs \u00b7 " +
      pct(r.t.p_shame, 0) + " plaque</span></div>";
  }).join("");
}

/* The crawl. Rebuilt only when its text actually changes — re-rendering it
   mid-scroll restarts the animation and looks broken. */
var tickerKey = "";

function paintTicker(teams){
  var quotes = teams.map(function(t){
    var d = sinceWeekStart(t.team_id);
    var move = (d === null || Math.abs(d) < 1) ? ""
      : ' <span class="' + (d >= 0 ? "up" : "dn") + '">' + (d >= 0 ? "\u25b2" : "\u25bc") +
        "$" + Math.abs(Math.round(d)).toLocaleString() + "</span>";
    return '<span class="q"><b>' + esc(t.abbrev) + '</b> <span class="v">' +
      fmtUsd(t.ev_usd) + "</span>" + move + "</span>";
  });

  var plaque = teams.slice().sort(function(a, b){ return b.p_shame - a.p_shame; })[0];
  if (plaque) quotes.push('<span class="q note"><b>PLAQUE WATCH</b> <span class="v">' +
    esc(plaque.abbrev) + " " + pct(plaque.p_shame, 0) + "</span></span>");

  var biggest = null;
  teams.forEach(function(t){
    if (!t.stakes) return;
    var sw = t.stakes.ev_win - t.stakes.ev_lose;
    if (!biggest || sw > biggest.sw) biggest = {t: t, sw: sw};
  });
  if (biggest) quotes.push('<span class="q note"><b>BIGGEST SWING</b> <span class="v">' +
    esc(biggest.t.abbrev) + " $" + Math.round(biggest.sw).toLocaleString() + " on week " +
    biggest.t.stakes.week + "</span></span>");

  var html = quotes.join("");
  if (html === tickerKey) return;             /* nothing new: let it keep rolling */
  tickerKey = html;
  el("tickertrack").innerHTML = html + html;  /* twice, so -50% loops seamlessly */
  el("ticker").hidden = false;
}

function detail(t){
  var q = teamParams(t.team_id) || {};
  var p = t.p_place, max = Math.max.apply(null, p);
  var bars = p.map(function(v, i){
    var cls = i === 0 ? " p1" : i === 1 ? " p2" : i === 2 ? " p3" : (i === p.length-1 ? " p12" : "");
    return '<i class="' + cls.trim() + '" style="height:' + Math.max(1, 100*v/max).toFixed(1) +
      '%" title="' + (i+1) + ": " + pct(v) + '"></i>';
  }).join("");
  var ax = p.map(function(v, i){ return "<span>" + (i+1) + "</span>"; }).join("");

  var inj = (q.injuries || []).length ?
    '<div class="inj"><b>Out / hurt</b>' + q.injuries.map(function(i){
      return '<div class="row"><span>' + esc(i.name) + " <em>" + esc(i.pos) + "</em></span>" +
        '<span>' + esc(i.on_ir ? "IR" : i.status.toLowerCase()) + " · " + i.cost.toFixed(1) + "/wk</span></div>";
    }).join("") + "</div>" : "";

  var gs = gradeScale();
  var lineup = (q.starters || []).length ?
    '<div class="lineup">' + q.starters.map(function(s){
      var pos = s.pos || s.slot, g = gradeOf(gs, pos, s.proj), sc = gs[pos];
      var tip = s.proj.toFixed(1) + "/wk" + (sc ? ", wire " + sc.wire.toFixed(1) +
                ", top " + sc.top.toFixed(1) : "");
      var mark = g ? '<span class="gr g' + g.toLowerCase() + '">' + g + "</span>"
                   : '<span class="gr">' + s.proj.toFixed(1) + "</span>";
      return '<div title="' + esc(s.name) + " " + tip + '"><b>' + esc(s.slot) + "</b> " +
        esc(shortName(s.name)) + " " + mark + "</div>";
    }).join("") + "</div>" : "";

  return '<div class="pt-mono-label">EV, over time</div>' +
    '<div class="chartbox" data-team="' + t.team_id + '">' + chartBody(t.team_id) + '</div>' +
    '<div class="pt-mono-label">Finish distribution</div><div class="dist">' + bars + "</div>" +
    '<div class="dist-ax">' + ax + "</div>" +
    '<div class="facts">' +
      "<div>Title <b>" + american(t.p_champ) + "</b></div>" +
      "<div>Playoffs <b>" + american(t.p_playoffs) + "</b></div>" +
      "<div>Plaque <b>" + american(t.p_shame) + "</b></div>" +
      "<div>Win total <b>o/u " + (Math.round(t.exp_wins * 2) / 2).toFixed(1) + "</b></div>" +
      "<div>Projected record <b>" + t.exp_wins.toFixed(1) + " – " +
        (params.reg_season_weeks - t.exp_wins).toFixed(1) + "</b></div>" +
      "<div>Projected points <b>" + Math.round(t.exp_pf) + "</b></div>" +
      "<div>Roster projects <b>" + (q.prior_playoff || 0).toFixed(1) + "/wk</b></div>" +
      "<div>Form vs. projection <b>" + (t.post_shift >= 0 ? "+" : "−") +
        Math.abs(t.post_shift).toFixed(1) + " pts/wk</b></div>" +
    "</div>" + inj +
    '<div class="pt-mono-label" style="margin-top:7px">Full-strength lineup</div>' + lineup;
}

/* ---------- boot ---------- */
/* #movers survives every repaint (only its innerHTML is replaced), so one
   delegated handler here outlives the buttons it serves. */
el("movers").onclick = function(e){
  var b = e.target.closest ? e.target.closest(".mb") : null;
  if(!b || !result) return;
  moverRange = b.dataset.mrange;
  paintMovers(result.teams.slice().sort(function(x, y){ return y.ev_usd - x.ev_usd; }));
};

/* Same delegated-handler trick as Movers: the buttons are redrawn on every
   repaint, so the listener has to live on the container that outlives them. */
el("close").onclick = function(e){
  var b = e.target.closest ? e.target.closest(".cb") : null;
  if(!b || !params) return;
  closeBand = Number(b.dataset.band);
  renderOdds();
  renderPaths(result);
  renderCalc();
  renderClose(params);
};

el("refresh").onclick = function(){ refresh(); };
el("ticker").onclick = function(){ el("ticker").classList.toggle("paused"); };
document.addEventListener("visibilitychange", function(){
  if(!document.hidden && Date.now() - new Date(lastOk).getTime() > 60000) refresh();
});
run();
refresh();
setInterval(function(){          /* cycle the hero until someone claims a team */
  if(MINE || !result) return;
  rotateAt += 1;
  paintHero(result.teams.slice().sort(function(a, b){ return b.ev_usd - a.ev_usd; }));
}, 6000);

setInterval(function(){
  var live = params.weeks.filter(function(w){ return w.state === "live"; })[0];
  /* the bracket is not in params.weeks, so its games have to be asked for */
  var b = result && result.bracket;
  var title = b && [b.final, b.third].some(function(g){ return g && g.state === "live"; });
  if(live || title || Date.now() - new Date(lastOk).getTime() > 600000) refresh();
}, 60000);
"""


def build() -> str:
    """`locked` builds the published page: no data baked in, only a lock screen
    and the fetchers for the encrypted files beside it."""
    params = json.loads(PARAMS.read_text())
    history = load_tape(params["season"])
    # Hand-kept, so treat a missing or malformed file as "nothing posted yet" rather
    # than failing the build -- the page just drops the panel.
    try:
        commish = json.loads(COMMISH.read_text())
    except (OSError, ValueError):
        commish = {"owners": {}, "columns": []}
    engine = (REPO / "scripts" / "ev_sim.js").read_text()
    share = int(params["share_usd"])
    body = (BODY.replace("$SHARE", f"${share}")
                .replace("$P1", f"{share*7:,}")
                .replace("$P2", f"{share*2:,}")
                .replace("$ENTRY", f"{share:,}"))
    # Where the browser can read the COMMITTED tape, which the sweep pushes every
    # few minutes, rather than the deployed copy, which only changes when the run
    # ends. Emitted from the environment so a local build simply has no raw base
    # and falls back to the file beside it. Public repository, so no credential.
    slug = os.environ.get("GITHUB_REPOSITORY")
    branch = os.environ.get("GITHUB_REF_NAME") or "main"
    tape_raw = (f"https://raw.githubusercontent.com/{slug}/{branch}/data/"
                if slug else None)
    script = (SCRIPT.replace("__TAPE_RAW__", json.dumps(tape_raw))
                    .replace("__COMMISH__", json.dumps(commish, separators=(",", ":")))
                    .replace("__PARAMS__", json.dumps(params, separators=(",", ":")))
                    .replace("__HISTORY__", json.dumps(history, separators=(",", ":")))
                    .replace("__SIMS__", str(SIMS)))
    week = params["current_week"]
    title = f"Pike EV — {params['season']} week {week}"
    return (head(title, CSS) + body
            + "<script>" + engine + "</script>"
            + "<script>" + script + "</script>"
            + "</body></html>\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(build())
    kb = args.out.stat().st_size / 1024
    print(f"[page] {args.out.name}  ({kb:.0f} KB, {SIMS} sims/run)")

    # The page bakes a copy of both files AND re-fetches them at runtime for
    # anything fresher. Publishing them here keeps a local build self-consistent:
    # otherwise stale siblings left in _site override the freshly baked data and
    # the tape silently reads older than it is.
    for src, name in ((PARAMS, "ev_season.json"), (TAPE, "ev_history.json")):
        if src.exists():
            (args.out.parent / name).write_text(src.read_text())
            print(f"[page] {name}  (from {src.relative_to(REPO)})")
        else:
            print(f"[page] WARNING {name} not written - {src.relative_to(REPO)} missing")


if __name__ == "__main__":
    main()
