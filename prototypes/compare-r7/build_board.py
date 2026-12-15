#!/usr/bin/env python3
"""Generate standalone offline decision-board.html for folio v2.2 Compare Tool (Round 7).

Embeds all 18 real GNOME VTE truecolor PNGs as inline base64 data URIs with zero
external network URLs, an inline SVG 3-tier fast-compare architecture diagram,
variant inspection, side-by-side comparison, click-to-zoom lightbox, and an
interactive Verdict + Per-Surface Recombination builder.
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path


def _inline_png(base_dir: Path, rel_path: str) -> str:
    p = (base_dir / rel_path).resolve()
    raw = p.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"


def build(manifest_path: Path, out_path: Path) -> None:
    base_dir = manifest_path.parent
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # Embed all 18 PNGs as base64 data URIs in the JS data payload
    variants_data = []
    img_count = 0
    for v in manifest["variants"]:
        frames_out = []
        for idx, fr in enumerate(v["frames"], start=1):
            data_uri = _inline_png(base_dir, fr["path"])
            img_count += 1
            frames_out.append({
                "id": f"{v['id']}-{fr['scene']}-{fr['size']}",
                "index": idx,
                "scene": fr["scene"],
                "scene_label": fr["scene_label"],
                "size": fr["size"],
                "label": fr["label"],
                "callouts": fr["callouts"],
                "src": data_uri,
            })
        variants_data.append({
            "id": v["id"],
            "short": v["short"],
            "name": v["name"],
            "tagline": v["tagline"],
            "summary": v["summary"],
            "pros": v["pros"],
            "cons": v["cons"],
            "frames": frames_out,
        })

    payload_json = json.dumps(
        {
            "title": manifest["title"],
            "subtitle": manifest["subtitle"],
            "question": manifest["question"],
            "run_command": manifest["run_command"],
            "variants": variants_data,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    title_esc = html.escape(manifest["title"])
    subtitle_esc = html.escape(manifest["subtitle"])
    question_esc = html.escape(manifest["question"])
    run_cmd_esc = html.escape(manifest["run_command"])

    doc = f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_esc}</title>
<style>
  :root,
  html[data-theme="dark"] {{
    --bg: #0f1115;
    --surface: #171a21;
    --surface-2: #1f242e;
    --border: #2c3342;
    --text: #eef1f7;
    --muted: #9aa4b8;
    --accent: #ff9f43;
    --accent-soft: rgba(255, 159, 67, 0.16);
    --blue: #60a5fa;
    --blue-soft: rgba(96, 165, 250, 0.15);
    --green: #4ade80;
    --green-soft: rgba(74, 222, 128, 0.15);
    --red: #f87171;
    --red-soft: rgba(248, 113, 113, 0.15);
    --warn: #fbbf24;
    --shadow: 0 12px 32px rgba(0, 0, 0, 0.42);
    --code-bg: #101319;
    --svg-card: #151922;
    --svg-stroke: #334155;
  }}

  html[data-theme="light"] {{
    --bg: #f6f7fb;
    --surface: #ffffff;
    --surface-2: #eef1f6;
    --border: #d5dce7;
    --text: #161b26;
    --muted: #4b5568;
    --accent: #c96008;
    --accent-soft: rgba(201, 96, 8, 0.12);
    --blue: #1d4ed8;
    --blue-soft: rgba(29, 78, 216, 0.10);
    --green: #15803d;
    --green-soft: rgba(21, 128, 61, 0.10);
    --red: #b91c1c;
    --red-soft: rgba(185, 28, 28, 0.10);
    --warn: #b45309;
    --shadow: 0 8px 24px rgba(15, 23, 42, 0.08);
    --code-bg: #f1f5f9;
    --svg-card: #f8fafc;
    --svg-stroke: #cbd5e1;
  }}

  * {{ box-sizing: border-box; }}

  body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, sans-serif;
    font-size: 15.5px;
    line-height: 1.58;
  }}

  .wrap {{
    max-width: 1460px;
    margin: 0 auto;
    padding: 24px 24px 72px;
  }}

  /* Header */
  header.hero {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 24px 28px;
    box-shadow: var(--shadow);
    margin-bottom: 22px;
  }}

  .hero-top {{
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    flex-wrap: wrap;
  }}

  .eyebrow {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--accent);
    background: var(--accent-soft);
    padding: 4px 10px;
    border-radius: 999px;
    margin-bottom: 10px;
  }}

  h1 {{
    margin: 0 0 8px;
    font-size: 26px;
    line-height: 1.25;
    letter-spacing: -0.015em;
  }}

  h2 {{
    margin: 0 0 12px;
    font-size: 20px;
    line-height: 1.3;
    letter-spacing: -0.01em;
  }}

  h3 {{
    margin: 0 0 8px;
    font-size: 16.5px;
    line-height: 1.35;
  }}

  .subtitle {{
    margin: 0;
    color: var(--muted);
    max-width: 960px;
  }}

  .theme-btn {{
    background: var(--surface-2);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
    font-size: 13.5px;
    cursor: pointer;
    white-space: nowrap;
  }}
  .theme-btn:hover {{ border-color: var(--accent); }}

  .question-banner {{
    margin-top: 16px;
    padding: 12px 16px;
    border-left: 4px solid var(--accent);
    background: var(--accent-soft);
    border-radius: 0 8px 8px 0;
    font-weight: 600;
  }}

  .kpi-strip {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
    gap: 12px;
    margin-top: 16px;
  }}

  .kpi {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
  }}

  .kpi-val {{
    font-size: 19px;
    font-weight: 800;
    color: var(--accent);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}

  .kpi-lbl {{
    font-size: 12.5px;
    color: var(--muted);
    margin-top: 2px;
  }}

  /* Sections */
  section.card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 22px 24px;
    margin-bottom: 22px;
    box-shadow: var(--shadow);
  }}

  .sec-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 14px;
  }}

  .sec-desc {{
    margin: 0 0 14px;
    color: var(--muted);
  }}

  /* Toolbar controls */
  .controls-bar {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    justify-content: space-between;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
    margin-bottom: 18px;
  }}

  .btn-group {{
    display: inline-flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }}

  .grp-label {{
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    margin-right: 4px;
  }}

  .pill {{
    background: var(--surface);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.12s ease, background 0.12s ease;
  }}

  .pill:hover {{ border-color: var(--accent); }}

  .pill.active {{
    background: var(--accent);
    color: #111317;
    border-color: var(--accent);
  }}

  .pill.active-blue {{
    background: var(--blue);
    color: #ffffff;
    border-color: var(--blue);
  }}

  /* Variant summary header */
  .variant-brief {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px 18px;
    margin-bottom: 18px;
  }}

  .variant-brief .tagline {{
    color: var(--accent);
    font-weight: 600;
    margin: 2px 0 8px;
  }}

  .pros-cons {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 14px;
    margin-top: 12px;
  }}

  .pc-box {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
  }}

  .pc-box.pros {{ border-top: 3px solid var(--green); }}
  .pc-box.cons {{ border-top: 3px solid var(--red); }}

  .pc-title {{
    font-size: 12.5px;
    font-weight: 800;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin-bottom: 6px;
  }}
  .pc-box.pros .pc-title {{ color: var(--green); }}
  .pc-box.cons .pc-title {{ color: var(--red); }}

  .pc-box ul {{
    margin: 0;
    padding-left: 18px;
    font-size: 14px;
  }}
  .pc-box li {{ margin-bottom: 4px; }}

  /* Screenshot frames */
  .frames-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(560px, 1fr));
    gap: 18px;
  }}

  .frames-grid.compare-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}

  @media (max-width: 980px) {{
    .frames-grid,
    .frames-grid.compare-grid {{
      grid-template-columns: 1fr;
    }}
  }}

  .frame-card {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }}

  .frame-head {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    border-bottom: 1px solid var(--border);
    background: var(--surface);
  }}

  .frame-title {{
    font-weight: 700;
    font-size: 14px;
  }}

  .badge-size {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--blue-soft);
    color: var(--blue);
    white-space: nowrap;
  }}

  .frame-img-wrap {{
    position: relative;
    background: #0c0c0c;
    cursor: zoom-in;
    border-bottom: 1px solid var(--border);
  }}

  .frame-img-wrap img {{
    display: block;
    width: 100%;
    height: auto;
  }}

  .zoom-hint {{
    position: absolute;
    right: 10px;
    bottom: 10px;
    background: rgba(12, 14, 18, 0.85);
    color: #eef1f7;
    font-size: 11.5px;
    font-weight: 600;
    padding: 3px 8px;
    border-radius: 6px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    pointer-events: none;
  }}

  .callouts {{
    margin: 0;
    padding: 12px 16px 14px 32px;
    font-size: 13.8px;
    color: var(--text);
  }}
  .callouts li {{ margin-bottom: 4px; }}

  /* Inline SVG Architecture Diagram */
  .svg-stage {{
    width: 100%;
    overflow-x: auto;
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
  }}

  .svg-stage svg {{
    display: block;
    width: 100%;
    max-width: 1260px;
    margin: 0 auto;
    height: auto;
  }}

  /* Matrix table */
  .table-wrap {{
    overflow-x: auto;
  }}

  table.matrix {{
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
  }}

  table.matrix th,
  table.matrix td {{
    border: 1px solid var(--border);
    padding: 10px 12px;
    text-align: left;
    vertical-align: top;
  }}

  table.matrix th {{
    background: var(--surface-2);
    font-weight: 700;
  }}

  table.matrix td.crit {{
    font-weight: 700;
    width: 17%;
    background: var(--surface-2);
  }}

  .tag-win {{
    display: inline-block;
    font-size: 11.5px;
    font-weight: 700;
    padding: 1px 7px;
    border-radius: 999px;
    background: var(--green-soft);
    color: var(--green);
    margin-bottom: 3px;
  }}

  /* Verdict & Recombination Builder */
  .verdict-grid {{
    display: grid;
    grid-template-columns: 1.25fr 1fr;
    gap: 18px;
  }}

  @media (max-width: 960px) {{
    .verdict-grid {{ grid-template-columns: 1fr; }}
  }}

  .picker-block {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 12px;
  }}

  .picker-block label.blk-title {{
    display: block;
    font-size: 13px;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--accent);
    margin-bottom: 8px;
  }}

  .radio-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }}

  .choice-chip {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 13.5px;
    cursor: pointer;
  }}

  .choice-chip input {{ accent-color: var(--accent); }}

  textarea.notes-box {{
    width: 100%;
    min-height: 76px;
    background: var(--surface);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px;
    font-family: inherit;
    font-size: 14px;
    resize: vertical;
  }}

  pre.verdict-out {{
    margin: 0;
    background: var(--code-bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13px;
    line-height: 1.5;
    white-space: pre-wrap;
    word-break: break-word;
  }}

  .action-row {{
    display: flex;
    gap: 10px;
    align-items: center;
    margin-top: 12px;
    flex-wrap: wrap;
  }}

  .btn-primary {{
    background: var(--accent);
    color: #111317;
    border: none;
    border-radius: 8px;
    padding: 9px 16px;
    font-weight: 800;
    font-size: 14px;
    cursor: pointer;
  }}
  .btn-primary:hover {{ filter: brightness(1.06); }}

  .copy-status {{
    font-size: 13.5px;
    font-weight: 600;
    color: var(--green);
  }}

  /* Practice / Run Locally */
  .cmd-box {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    background: var(--code-bg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 14px;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 13px;
    overflow-x: auto;
  }}

  /* Lightbox */
  .lightbox {{
    position: fixed;
    inset: 0;
    background: rgba(6, 8, 12, 0.92);
    display: none;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 20px;
    z-index: 9999;
  }}
  .lightbox.open {{ display: flex; }}

  .lb-bar {{
    width: 100%;
    max-width: 1260px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    color: #eef1f7;
    margin-bottom: 10px;
  }}

  .lb-img {{
    max-width: 100%;
    max-height: 78vh;
    border: 1px solid #3c465a;
    border-radius: 8px;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.7);
  }}

  .lb-cap {{
    color: #cbd5e1;
    font-size: 14px;
    margin-top: 10px;
    max-width: 1100px;
    text-align: center;
  }}

  .lb-btn {{
    background: #1f242e;
    color: #eef1f7;
    border: 1px solid #475569;
    border-radius: 7px;
    padding: 6px 12px;
    font-weight: 700;
    cursor: pointer;
  }}
  .lb-btn:hover {{ border-color: #ff9f43; }}

  footer.foot {{
    text-align: center;
    color: var(--muted);
    font-size: 13px;
    margin-top: 16px;
  }}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="hero-top">
      <div>
        <div class="eyebrow">folio v2.2 · Round 7 TUI Prototype · 100% Offline Decision Board</div>
        <h1>{title_esc}</h1>
        <p class="subtitle">{subtitle_esc}</p>
      </div>
      <button type="button" id="theme-toggle" class="theme-btn" aria-label="Toggle color theme">Theme: Dark</button>
    </div>
    <div class="question-banner">Decision Gate: {question_esc}</div>
    <div class="kpi-strip">
      <div class="kpi">
        <div class="kpi-val">{img_count} PNGs</div>
        <div class="kpi-lbl">Real GNOME VTE truecolor captures (3 options × 3 scenes × 2 sizes)</div>
      </div>
      <div class="kpi">
        <div class="kpi-val">3-Tier Fast Scan</div>
        <div class="kpi-lbl">0B metadata → 8KB edge probe → 64KB short-circuit (0 full-file RAM)</div>
      </div>
      <div class="kpi">
        <div class="kpi-val">4 Export Formats</div>
        <div class="kpi-lbl">HTML Side-by-Side · Markdown · CSV (formula-safe) · Unified .diff</div>
      </div>
      <div class="kpi">
        <div class="kpi-val">0 External Deps</div>
        <div class="kpi-lbl">Zero WinMerge / Beyond Compare / diff.exe installs needed (pure Python)</div>
      </div>
    </div>
  </header>

  <section class="card" id="sec-architecture">
    <div class="sec-head">
      <h2 id="arch-title">1. Why folio Compare Is Fast &amp; Memory-Bounded (Shared Engine Under All 3 UIs)</h2>
    </div>
    <p class="sec-desc">
      All three UI options run on the exact same high-throughput, bounded-RAM engine so corporate laptops and SMB shares stay responsive even on multi-gigabyte release trees — no WinMerge or Beyond Compare install required.
    </p>
    <div class="svg-stage">
      <svg viewBox="0 0 1160 270" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="3-tier progressive compare engine and export pipeline diagram">
        <defs>
          <marker id="arr-accent" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#ff9f43"/>
          </marker>
          <marker id="arr-blue" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#60a5fa"/>
          </marker>
          <marker id="arr-green" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 1 L 10 5 L 0 9 z" fill="#4ade80"/>
          </marker>
        </defs>

        <!-- Tier 0 -->
        <rect x="16" y="24" width="215" height="118" rx="10" fill="#171d28" stroke="#60a5fa" stroke-width="2"/>
        <text x="30" y="48" fill="#60a5fa" font-family="ui-monospace,monospace" font-size="12" font-weight="700">TIER 0 · 0 BYTES READ</text>
        <text x="30" y="70" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="14" font-weight="700">os.scandir Tree Walk</text>
        <text x="30" y="92" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Size mismatch → Instant DIFF</text>
        <text x="30" y="110" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Fast mode: same size+mtime</text>
        <text x="30" y="128" fill="#4ade80" font-family="ui-monospace,monospace" font-size="11.5">Skips ~95%+ unchanged files</text>

        <line x1="231" y1="83" x2="266" y2="83" stroke="#ff9f43" stroke-width="2.2" marker-end="url(#arr-accent)"/>

        <!-- Tier 1 -->
        <rect x="272" y="24" width="215" height="118" rx="10" fill="#171d28" stroke="#ff9f43" stroke-width="2"/>
        <text x="286" y="48" fill="#ff9f43" font-family="ui-monospace,monospace" font-size="12" font-weight="700">TIER 1 · ≤ 8 KB READ</text>
        <text x="286" y="70" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="14" font-weight="700">Head 4 KB + Tail 4 KB</text>
        <text x="286" y="92" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Same-size candidates only</text>
        <text x="286" y="110" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Catches headers, CRCs, footers</text>
        <text x="286" y="128" fill="#ff9f43" font-family="ui-monospace,monospace" font-size="11.5">Avoids streaming multi-MBs</text>

        <line x1="487" y1="83" x2="522" y2="83" stroke="#ff9f43" stroke-width="2.2" marker-end="url(#arr-accent)"/>

        <!-- Tier 2 -->
        <rect x="528" y="24" width="225" height="118" rx="10" fill="#171d28" stroke="#fbbf24" stroke-width="2"/>
        <text x="542" y="48" fill="#fbbf24" font-family="ui-monospace,monospace" font-size="12" font-weight="700">TIER 2 · 64 KB STREAM</text>
        <text x="542" y="70" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="14" font-weight="700">Chunked Short-Circuit</text>
        <text x="542" y="92" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Stops on 1st differing chunk</text>
        <text x="542" y="110" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Fixed 128 KB RAM ceiling</text>
        <text x="542" y="128" fill="#fbbf24" font-family="ui-monospace,monospace" font-size="11.5">Cancellable · SMB-safe</text>

        <line x1="753" y1="83" x2="788" y2="83" stroke="#4ade80" stroke-width="2.2" marker-end="url(#arr-green)"/>

        <!-- File / Hex Diff Engine -->
        <rect x="794" y="24" width="350" height="118" rx="10" fill="#171d28" stroke="#4ade80" stroke-width="2"/>
        <text x="808" y="48" fill="#4ade80" font-family="ui-monospace,monospace" font-size="12" font-weight="700">FILE / HEX DIFF ENGINE (ON DEMAND)</text>
        <text x="808" y="70" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="14" font-weight="700">Anchor-Split Text + Windowed Hex</text>
        <text x="808" y="92" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Unique-line anchor split prevents O(N²) diff stalls</text>
        <text x="808" y="110" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• Lazy viewport-only intra-line char spans (0.8 ms)</text>
        <text x="808" y="128" fill="#4ade80" font-family="ui-monospace,monospace" font-size="11.5">Binary files → 64 KB windowed hex (zero OOM)</text>

        <!-- Export + Safe Sync Row -->
        <line x1="640" y1="142" x2="640" y2="174" stroke="#60a5fa" stroke-width="2" marker-end="url(#arr-blue)"/>
        <line x1="969" y1="142" x2="969" y2="174" stroke="#4ade80" stroke-width="2" marker-end="url(#arr-green)"/>

        <rect x="16" y="180" width="530" height="72" rx="10" fill="#171d28" stroke="#334155" stroke-width="1.5"/>
        <text x="32" y="204" fill="#60a5fa" font-family="ui-monospace,monospace" font-size="12" font-weight="700">SAFE SYNC &amp; GUARDRAILS (REUSES folio/fileops.py)</text>
        <text x="32" y="226" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="13">• Symlinks &amp; NTFS junctions never followed blindly · Pre-flight overwrite plan</text>
        <text x="32" y="244" fill="#9aa4b8" font-family="system-ui,sans-serif" font-size="12">• ThreadPoolExecutor I/O worker keeps Textual UI at 60 FPS with live Cancel (Esc)</text>

        <rect x="568" y="180" width="576" height="72" rx="10" fill="#171d28" stroke="#ff9f43" stroke-width="2"/>
        <text x="584" y="204" fill="#ff9f43" font-family="ui-monospace,monospace" font-size="12" font-weight="700">ON-DEMAND EXPORT PIPELINE (E / Ctrl+E / CLICKABLE CHIP)</text>
        <text x="584" y="226" fill="#eef1f7" font-family="system-ui,sans-serif" font-size="13">• Self-contained HTML (XSS-escaped) · Markdown · CSV (formula-safe) · Unified .diff</text>
        <text x="584" y="244" fill="#4ade80" font-family="ui-monospace,monospace" font-size="11.5">Atomic temp file + os.replace · never overwrites symlinks · optional clipboard path copy</text>
      </svg>
    </div>
  </section>

  <section class="card" id="sec-explorer">
    <div class="sec-head">
      <h2 id="explorer-title">2. Interactive Prototype Gallery (Real GNOME VTE Truecolor Captures)</h2>
      <span id="frame-counter" class="badge-size">Showing 6 of 18 captures</span>
    </div>

    <div class="controls-bar">
      <div class="btn-group" role="group" aria-label="View mode">
        <span class="grp-label">View</span>
        <button type="button" class="pill active" data-mode="single" data-opt="A">Option A · Classic Modal</button>
        <button type="button" class="pill" data-mode="single" data-opt="B">Option B · Master-Detail</button>
        <button type="button" class="pill" data-mode="single" data-opt="C">Option C · Triage+Minimap</button>
        <button type="button" class="pill" data-mode="compare" data-pair="A,B">Compare A vs B</button>
        <button type="button" class="pill" data-mode="compare" data-pair="A,C">Compare A vs C</button>
        <button type="button" class="pill" data-mode="compare" data-pair="B,C">Compare B vs C</button>
      </div>

      <div class="btn-group" role="group" aria-label="Viewport size">
        <span class="grp-label">Size</span>
        <button type="button" class="pill active-blue" data-size="150x44">150×44 Wide</button>
        <button type="button" class="pill" data-size="120x34">120×34 Laptop</button>
        <button type="button" class="pill" data-size="all">Both Sizes</button>
      </div>

      <div class="btn-group" role="group" aria-label="Scene filter">
        <span class="grp-label">Scene</span>
        <button type="button" class="pill active-blue" data-scene="all">All 3 Scenes</button>
        <button type="button" class="pill" data-scene="folder_diff">1 · Folder</button>
        <button type="button" class="pill" data-scene="file_hex_diff">2 · File/Hex</button>
        <button type="button" class="pill" data-scene="export_sync">3 · Export</button>
      </div>
    </div>

    <div id="variant-brief-slot"></div>
    <div id="frames-slot" class="frames-grid"></div>
  </section>

  <section class="card" id="sec-matrix">
    <h2 id="matrix-title">3. Side-by-Side Tradeoff Matrix (Options A vs B vs C)</h2>
    <div class="table-wrap">
      <table class="matrix">
        <thead>
          <tr>
            <th>Dimension</th>
            <th>Option A · Classic Modal</th>
            <th>Option B · Master-Detail</th>
            <th>Option C · Triage + Minimap</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td class="crit">Folder Compare Layout</td>
            <td><span class="tag-win">Max familiarity</span><br>Symmetric <code>Left | Status | Right</code> columns with sizes &amp; Modified dates on both sides.</td>
            <td><span class="tag-win">Fastest triage</span><br>35% Diff Tree + 65% live unified file preview — arrow ↑/↓ inspects every file with zero Enter/Esc loop.</td>
            <td><span class="tag-win">Most visual</span><br>Proportional <code>DIFF MAP</code> block bar + unified single-path table with Sync arrows, Byte Delta, and Tier.</td>
          </tr>
          <tr>
            <td class="crit">File &amp; Binary Diff</td>
            <td>Full-width side-by-side intra-line code diff (max code columns) + toggleable <code>h</code> Hex view.</td>
            <td>Instant unified preview on right + <code>Enter/z</code> zooms into full-width Side-by-Side or 64 KB windowed Binary Hex Diff.</td>
            <td>Side-by-side code diff flanked by 6-col vertical Hunk Minimap rail with <code>▶</code> viewport markers.</td>
          </tr>
          <tr>
            <td class="crit">Export UX (<code>E</code>)</td>
            <td>Centered 78-col Export Modal (Format 1-4, Scope, Inline Diffs, Output Path, <code>Enter</code> / <code>y</code> / <code>Esc</code>).</td>
            <td><span class="tag-win">Matches folio Bash Drawer</span><br>4-row slide-up Bottom Export Drawer — diff stays visible above while exporting.</td>
            <td>Split Bottom Action Dock pairing Batch Sync Pre-Flight (left) with Export Report (right).</td>
          </tr>
          <tr>
            <td class="crit">Laptop Fit (120×34)</td>
            <td>Auto-tucks Modified timestamps cleanly; full side-by-side code stays wide.</td>
            <td>Live unified preview excels at 120×34; Hex view auto-hides ASCII below 130 cols.</td>
            <td>Folder table fits all 7 columns cleanly; Minimap uses 7 cols in File Diff.</td>
          </tr>
          <tr>
            <td class="crit">Best Recombination Potential</td>
            <td>Classic side-by-side code &amp; centered modal precision.</td>
            <td>Master-detail live preview + slide-up Export Drawer + 64 KB Hex zoom.</td>
            <td>Proportional <code>DIFF MAP</code> hero bar + vertical Hunk Minimap + directional sync queue.</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>

  <section class="card" id="sec-verdict">
    <h2 id="verdict-title">4. Build Your Decision Verdict (Whole Option OR Custom Recombination)</h2>
    <p class="sec-desc">
      Pick a complete option or mix-and-match your favorite surfaces below, then click <strong>Copy Markdown Verdict</strong> and paste it into chat to unlock Batch 2 Stage E1.
    </p>
    <div class="verdict-grid">
      <div>
        <div class="picker-block">
          <label class="blk-title">Selection Mode</label>
          <div class="radio-row">
            <label class="choice-chip"><input type="radio" name="v_mode" value="A"> Option A · Classic Modal</label>
            <label class="choice-chip"><input type="radio" name="v_mode" value="B" checked> Option B · Master-Detail</label>
            <label class="choice-chip"><input type="radio" name="v_mode" value="C"> Option C · Triage + Minimap</label>
            <label class="choice-chip"><input type="radio" name="v_mode" value="MIX"> Custom Recombination</label>
          </div>
        </div>

        <div class="picker-block">
          <label class="blk-title">Per-Surface Choices (auto-populated or customized)</label>
          <div style="display:grid; gap:10px;">
            <div>
              <strong>Folder Compare Layout:</strong>
              <div class="radio-row" style="margin-top:4px;">
                <label class="choice-chip"><input type="radio" name="s_folder" value="A: Symmetric Left|Status|Right table"> A · 2-Col Table</label>
                <label class="choice-chip"><input type="radio" name="s_folder" value="B: 35/65 Diff Tree + Live Unified Preview" checked> B · Master-Detail</label>
                <label class="choice-chip"><input type="radio" name="s_folder" value="C: Proportional DIFF MAP + Sync Queue table"> C · Triage + DIFF MAP</label>
                <label class="choice-chip"><input type="radio" name="s_folder" value="B+C: Master-Detail + top DIFF MAP bar"> B+C · Master-Detail + DIFF MAP</label>
              </div>
            </div>
            <div>
              <strong>File &amp; Binary Diff View:</strong>
              <div class="radio-row" style="margin-top:4px;">
                <label class="choice-chip"><input type="radio" name="s_file" value="A: Full-width Side-by-Side + Hex toggle"> A · Side-by-Side</label>
                <label class="choice-chip"><input type="radio" name="s_file" value="B: Live Unified Preview + Zoom Side-by-Side & 64 KB Hex" checked> B · Preview + Zoom Hex</label>
                <label class="choice-chip"><input type="radio" name="s_file" value="C: Side-by-Side + Vertical Hunk Minimap rail"> C · Side-by-Side + Minimap</label>
              </div>
            </div>
            <div>
              <strong>Export UX Surface:</strong>
              <div class="radio-row" style="margin-top:4px;">
                <label class="choice-chip"><input type="radio" name="s_export" value="A: Centered Export Report Modal"> A · Centered Modal</label>
                <label class="choice-chip"><input type="radio" name="s_export" value="B: Slide-Up Bottom Export Drawer (non-blocking)" checked> B · Bottom Drawer</label>
                <label class="choice-chip"><input type="radio" name="s_export" value="C: Split Sync Pre-Flight + Export Dock"> C · Split Sync+Export Dock</label>
              </div>
            </div>
            <div>
              <strong>Export Key Binding &amp; Formats:</strong>
              <div class="radio-row" style="margin-top:4px;">
                <label class="choice-chip"><input type="radio" name="s_key" value="E + Ctrl+E + TopBar [E Export] chip" checked> E &amp; Ctrl+E + Chip</label>
                <label class="choice-chip"><input type="radio" name="s_key" value="E + TopBar [E Export] chip only"> E + Chip only</label>
              </div>
              <div class="radio-row" style="margin-top:6px;">
                <label class="choice-chip"><input type="checkbox" name="s_fmt" value="HTML Side-by-Side" checked> HTML Side-by-Side</label>
                <label class="choice-chip"><input type="checkbox" name="s_fmt" value="Markdown" checked> Markdown (.md)</label>
                <label class="choice-chip"><input type="checkbox" name="s_fmt" value="CSV" checked> CSV (formula-safe)</label>
                <label class="choice-chip"><input type="checkbox" name="s_fmt" value="Unified .diff" checked> Unified .diff</label>
              </div>
            </div>
          </div>
        </div>

        <div class="picker-block">
          <label class="blk-title" for="v-notes">Additional Notes / Tweaks (optional)</label>
          <textarea id="v-notes" class="notes-box" placeholder="e.g., Add Option C's DIFF MAP bar on top of Option B, keep E Export drawer, and include sync pre-flight..."></textarea>
        </div>
      </div>

      <div>
        <h3 id="verdict-preview-title">Ready-to-Paste Verdict</h3>
        <pre id="verdict-preview" class="verdict-out"></pre>
        <div class="action-row">
          <button type="button" id="copy-verdict-btn" class="btn-primary">Copy Markdown Verdict</button>
          <span id="copy-status" class="copy-status" aria-live="polite"></span>
        </div>
      </div>
    </div>
  </section>

  <section class="card" id="sec-practice">
    <h2 id="practice-title">5. Try the Interactive Prototype Live on Your Own Machine</h2>
    <p class="sec-desc">
      Run the throwaway Textual prototype directly in your terminal to press <code>a</code>/<code>b</code>/<code>c</code> (switch options live), <code>1</code>/<code>2</code>/<code>3</code> (switch scenes), and <code>↑</code>/<code>↓</code> (move row selection):
    </p>
    <div class="cmd-box">
      <code id="run-cmd-text">{run_cmd_esc}</code>
      <button type="button" id="copy-cmd-btn" class="pill">Copy Command</button>
    </div>
  </section>

  <footer class="foot">
    folio v2.2 Round 7 Compare Tool Decision Board · 100% standalone offline HTML · 18 GNOME VTE truecolor PNGs embedded inline · Zero external CDNs
  </footer>
</div>

<!-- Lightbox emitted BEFORE script -->
<div id="lightbox" class="lightbox" role="dialog" aria-modal="true" aria-label="Full resolution screenshot preview">
  <div class="lb-bar">
    <strong id="lb-title">Preview</strong>
    <div class="btn-group">
      <button type="button" id="lb-prev" class="lb-btn">← Prev</button>
      <button type="button" id="lb-next" class="lb-btn">Next →</button>
      <button type="button" id="lb-close" class="lb-btn">Esc · Close</button>
    </div>
  </div>
  <img id="lb-img" class="lb-img" alt="Zoomed terminal capture">
  <div id="lb-cap" class="lb-cap"></div>
</div>

<script>
(function () {{
  "use strict";

  const DATA = {payload_json};

  const state = {{
    mode: "single",       // "single" | "compare"
    opt: "A",             // "A" | "B" | "C"
    pair: ["A", "B"],
    size: "150x44",       // "150x44" | "120x34" | "all"
    scene: "all",         // "all" | "folder_diff" | "file_hex_diff" | "export_sync"
    visibleFrames: [],
    lbIndex: 0
  }};

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const variantById = (id) => DATA.variants.find((v) => v.id === id) || DATA.variants[0];

  function escHtml(s) {{
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }}

  function renderBrief(v) {{
    return (
      '<div class="variant-brief">' +
        '<h3>' + escHtml(v.name) + '</h3>' +
        '<div class="tagline">' + escHtml(v.tagline) + '</div>' +
        '<p style="margin:0;">' + escHtml(v.summary) + '</p>' +
        '<div class="pros-cons">' +
          '<div class="pc-box pros"><div class="pc-title">Strengths</div><ul>' +
            v.pros.map((p) => '<li>' + escHtml(p) + '</li>').join('') +
          '</ul></div>' +
          '<div class="pc-box cons"><div class="pc-title">Tradeoffs</div><ul>' +
            v.cons.map((c) => '<li>' + escHtml(c) + '</li>').join('') +
          '</ul></div>' +
        '</div>' +
      '</div>'
    );
  }}

  function frameCardHtml(fr, flatIdx, prefix) {{
    const headTitle = (prefix ? prefix + ' · ' : '') + fr.label;
    return (
      '<article class="frame-card">' +
        '<div class="frame-head">' +
          '<span class="frame-title">' + escHtml(headTitle) + '</span>' +
          '<span class="badge-size">' + escHtml(fr.size) + '</span>' +
        '</div>' +
        '<div class="frame-img-wrap" data-lb-idx="' + flatIdx + '">' +
          '<img src="' + fr.src + '" alt="' + escHtml(headTitle) + '" loading="lazy">' +
          '<span class="zoom-hint">Click to zoom</span>' +
        '</div>' +
        '<ol class="callouts">' +
          fr.callouts.map((c) => '<li>' + escHtml(c) + '</li>').join('') +
        '</ol>' +
      '</article>'
    );
  }}

  function filterFrames(v) {{
    return v.frames.filter((f) => {{
      const okSize = state.size === "all" || f.size === state.size;
      const okScene = state.scene === "all" || f.scene === state.scene;
      return okSize && okScene;
    }});
  }}

  function renderGallery() {{
    const briefSlot = $("#variant-brief-slot");
    const framesSlot = $("#frames-slot");
    const counter = $("#frame-counter");
    state.visibleFrames = [];

    if (state.mode === "single") {{
      const v = variantById(state.opt);
      briefSlot.innerHTML = renderBrief(v);
      framesSlot.className = "frames-grid";
      const list = filterFrames(v);
      let htmlOut = "";
      list.forEach((fr) => {{
        const idx = state.visibleFrames.length;
        state.visibleFrames.push({{ title: v.short + " · " + fr.label, src: fr.src, cap: fr.callouts.join(" · ") }});
        htmlOut += frameCardHtml(fr, idx, "");
      }});
      framesSlot.innerHTML = htmlOut;
      counter.textContent = "Showing " + list.length + " of 18 captures (" + v.short + ")";
    }} else {{
      const va = variantById(state.pair[0]);
      const vb = variantById(state.pair[1]);
      briefSlot.innerHTML =
        '<div class="variant-brief"><h3>Side-by-Side Comparison: ' +
        escHtml(va.short) + ' vs ' + escHtml(vb.short) + '</h3>' +
        '<p style="margin:0;color:var(--muted);">Aligned by scene and terminal viewport size. Click any screenshot to zoom at native resolution.</p></div>';
      framesSlot.className = "frames-grid compare-grid";
      const la = filterFrames(va);
      const lb = filterFrames(vb);
      const count = Math.min(la.length, lb.length);
      let htmlOut = "";
      for (let i = 0; i < count; i++) {{
        const fa = la[i];
        const fb = lb[i];
        const idxA = state.visibleFrames.length;
        state.visibleFrames.push({{ title: va.short + " · " + fa.label, src: fa.src, cap: fa.callouts.join(" · ") }});
        htmlOut += frameCardHtml(fa, idxA, va.short);

        const idxB = state.visibleFrames.length;
        state.visibleFrames.push({{ title: vb.short + " · " + fb.label, src: fb.src, cap: fb.callouts.join(" · ") }});
        htmlOut += frameCardHtml(fb, idxB, vb.short);
      }}
      framesSlot.innerHTML = htmlOut;
      counter.textContent = "Comparing " + (count * 2) + " paired captures (" + va.short + " vs " + vb.short + ")";
    }}

    // Bind lightbox clicks
    $$(".frame-img-wrap").forEach((el) => {{
      el.addEventListener("click", () => {{
        const idx = parseInt(el.getAttribute("data-lb-idx") || "0", 10);
        openLightbox(idx);
      }});
    }});
  }}

  // Lightbox controls
  const lb = $("#lightbox");
  const lbImg = $("#lb-img");
  const lbTitle = $("#lb-title");
  const lbCap = $("#lb-cap");

  function showLightboxFrame(idx) {{
    if (!state.visibleFrames.length) return;
    state.lbIndex = (idx + state.visibleFrames.length) % state.visibleFrames.length;
    const item = state.visibleFrames[state.lbIndex];
    lbTitle.textContent = item.title + " (" + (state.lbIndex + 1) + "/" + state.visibleFrames.length + ")";
    lbImg.src = item.src;
    lbCap.textContent = item.cap;
  }}

  function openLightbox(idx) {{
    showLightboxFrame(idx);
    lb.classList.add("open");
  }}

  function closeLightbox() {{
    lb.classList.remove("open");
  }}

  $("#lb-close").addEventListener("click", closeLightbox);
  $("#lb-prev").addEventListener("click", () => showLightboxFrame(state.lbIndex - 1));
  $("#lb-next").addEventListener("click", () => showLightboxFrame(state.lbIndex + 1));
  lb.addEventListener("click", (e) => {{ if (e.target === lb) closeLightbox(); }});

  document.addEventListener("keydown", (e) => {{
    if (!lb.classList.contains("open")) return;
    if (e.key === "Escape") closeLightbox();
    if (e.key === "ArrowLeft") showLightboxFrame(state.lbIndex - 1);
    if (e.key === "ArrowRight") showLightboxFrame(state.lbIndex + 1);
  }});

  // Toolbar event wiring
  $$("[data-mode]").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      $$("[data-mode]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.mode = btn.getAttribute("data-mode");
      if (state.mode === "single") {{
        state.opt = btn.getAttribute("data-opt");
      }} else {{
        state.pair = btn.getAttribute("data-pair").split(",");
      }}
      renderGallery();
    }});
  }});

  $$("[data-size]").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      $$("[data-size]").forEach((b) => b.classList.remove("active-blue"));
      btn.classList.add("active-blue");
      state.size = btn.getAttribute("data-size");
      renderGallery();
    }});
  }});

  $$("[data-scene]").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      $$("[data-scene]").forEach((b) => b.classList.remove("active-blue"));
      btn.classList.add("active-blue");
      state.scene = btn.getAttribute("data-scene");
      renderGallery();
    }});
  }});

  // Theme toggle
  const themeBtn = $("#theme-toggle");
  function applyTheme(t) {{
    document.documentElement.setAttribute("data-theme", t);
    themeBtn.textContent = "Theme: " + (t === "dark" ? "Dark" : "Light");
  }}
  themeBtn.addEventListener("click", () => {{
    const cur = document.documentElement.getAttribute("data-theme") || "dark";
    applyTheme(cur === "dark" ? "light" : "dark");
  }});

  // Verdict & Per-Surface Recombination Builder
  const PRESETS = {{
    A: {{
      s_folder: "A: Symmetric Left|Status|Right table",
      s_file: "A: Full-width Side-by-Side + Hex toggle",
      s_export: "A: Centered Export Report Modal"
    }},
    B: {{
      s_folder: "B: 35/65 Diff Tree + Live Unified Preview",
      s_file: "B: Live Unified Preview + Zoom Side-by-Side & 64 KB Hex",
      s_export: "B: Slide-Up Bottom Export Drawer (non-blocking)"
    }},
    C: {{
      s_folder: "C: Proportional DIFF MAP + Sync Queue table",
      s_file: "C: Side-by-Side + Vertical Hunk Minimap rail",
      s_export: "C: Split Sync Pre-Flight + Export Dock"
    }}
  }};

  function checkedVal(name) {{
    const el = document.querySelector('input[name="' + name + '"]:checked');
    return el ? el.value : "";
  }}

  function updateVerdict() {{
    const mode = checkedVal("v_mode") || "B";
    const folder = checkedVal("s_folder");
    const fileV = checkedVal("s_file");
    const expV = checkedVal("s_export");
    const keyV = checkedVal("s_key");
    const fmts = $$('input[name="s_fmt"]:checked').map((el) => el.value);
    const notes = ($("#v-notes").value || "").trim();

    const modeLabel =
      mode === "A" ? "Option A (Classic Modal)" :
      mode === "B" ? "Option B (Master-Detail Workbench)" :
      mode === "C" ? "Option C (Triage + Minimap)" :
      "Custom Recombination";

    const lines = [
      "### folio v2.2 Compare Tool — Round 7 Prototype Verdict",
      "- **Decision:** " + modeLabel,
      "- **Folder Compare Layout:** " + folder,
      "- **File & Binary Diff View:** " + fileV,
      "- **Export UX Surface:** " + expV,
      "- **Export Entrypoint:** " + keyV,
      "- **Export Formats:** " + (fmts.length ? fmts.join(", ") : "(none selected)")
    ];
    if (notes) {{
      lines.push("- **Notes:** " + notes);
    }}
    lines.push("- **E0 Increment Plan (.dev-flow-v2.2):** Approved — proceed to Stage E1 (`inc-1` Fast Folder Compare).");
    $("#verdict-preview").textContent = lines.join("\\n");
  }}

  $$('input[name="v_mode"]').forEach((el) => {{
    el.addEventListener("change", () => {{
      const p = PRESETS[el.value];
      if (p) {{
        Object.keys(p).forEach((k) => {{
          $$('input[name="' + k + '"]').forEach((r) => {{
            r.checked = (r.value === p[k]);
          }});
        }});
      }}
      updateVerdict();
    }});
  }});

  $$('input[name="s_folder"], input[name="s_file"], input[name="s_export"]').forEach((el) => {{
    el.addEventListener("change", () => {{
      const mixRadio = document.querySelector('input[name="v_mode"][value="MIX"]');
      if (mixRadio) mixRadio.checked = true;
      updateVerdict();
    }});
  }});

  $$('input[name="s_key"], input[name="s_fmt"]').forEach((el) => el.addEventListener("change", updateVerdict));
  $("#v-notes").addEventListener("input", updateVerdict);

  function copyText(txt, statusEl) {{
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(txt).then(
        () => {{ statusEl.textContent = "Copied to clipboard!"; }},
        () => {{ statusEl.textContent = "Select text above and copy (Ctrl+C)."; }}
      );
    }} else {{
      statusEl.textContent = "Select text above and copy (Ctrl+C).";
    }}
  }}

  $("#copy-verdict-btn").addEventListener("click", () => {{
    copyText($("#verdict-preview").textContent, $("#copy-status"));
  }});

  $("#copy-cmd-btn").addEventListener("click", () => {{
    copyText($("#run-cmd-text").textContent, $("#copy-cmd-btn"));
  }});

  // Initial render
  applyTheme("dark");
  renderGallery();
  updateVerdict();
}})();
</script>
</body>
</html>
"""
    out_path.write_text(doc, encoding="utf-8")
    print(f"BUILT {out_path} ({out_path.stat().st_size:,} bytes, {img_count} embedded VTE PNGs)")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    build(root / "board_manifest.json", root / "decision-board.html")
