"""Build deck-site/index.html: a standalone web version of the deck in deck/project.

The deck itself lives as a Slides artifact; deck/project is a copy of its files. This turns
them into one static page that presents in any browser:
  - arrow keys, space, click or swipe to move; Home/End jump; N shows speaker notes;
  - slides are 1920x1080 and scale to fit the window;
  - Slides-only elements become plain HTML: <x-connector> becomes an inline SVG arrow,
    and page numbers are written in (a hidden slide would not count in a CSS counter).

Run:  uv run python scripts/build_deck_site.py
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "deck" / "project"
OUT = ROOT / "deck-site" / "index.html"

CONNECTOR_RE = re.compile(r"<x-connector([^>]*)></x-connector>")
ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


def connector_svg(attrs: str, n: int) -> str:
    """An <x-connector> as an absolutely placed SVG line with an arrowhead."""
    a = dict(ATTR_RE.findall(attrs))
    style = dict(
        (k.strip(), v.strip())
        for k, v in (part.split(":", 1) for part in a.get("style", "").split(";") if ":" in part)
    )
    color = style.get("color", "#0057FF")
    width = float(style.get("border-width", "2px").rstrip("px") or 2)
    dash = ' stroke-dasharray="10 8"' if style.get("border-style") == "dashed" else ""
    x1, y1, x2, y2 = (a[k] for k in ("x1", "y1", "x2", "y2"))
    head = a.get("head", "end") != "none"
    marker = (
        f'<defs><marker id="arrow{n}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" '
        f'markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="{color}"/></marker></defs>'
        if head else ""
    )
    end = f' marker-end="url(#arrow{n})"' if head else ""
    return (
        f'<svg aria-hidden="true" width="1" height="1" '
        f'style="position:absolute;left:0;top:0;overflow:visible;pointer-events:none">{marker}'
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"{dash}{end}/></svg>'
    )


def main() -> None:
    deck = json.loads((SRC / "deck.json").read_text())
    css = (SRC / "deck.css").read_text()
    fonts = "".join(f'<link rel="stylesheet" href="{html.escape(f["href"])}">'
                    for f in deck.get("faces", {}).values() if f.get("href"))
    slides, counter = [], 0
    for i, slide_id in enumerate(deck["order"], start=1):
        s = (SRC / "slides" / f"{slide_id}.html").read_text()

        def repl(m: re.Match) -> str:
            nonlocal counter
            counter += 1
            return connector_svg(m.group(1), counter)

        s = CONNECTOR_RE.sub(repl, s)
        s = s.replace('<p class="pageno"></p>', f'<p class="pageno-static">{i}</p>')
        slides.append(s)

    title = html.escape(deck.get("title", "Deck"))
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="A briefing on ontologies, semantic layers and Open Semantic Interchange (OSI).">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
{fonts}
<style>
* {{ margin: 0 }}
html, body {{ height: 100%; background: #070B18; overflow: hidden }}
h1 {{ font-size: 96px; font-weight: 600 }} h2 {{ font-size: 64px; font-weight: 600 }} h3 {{ font-size: 44px; font-weight: 600 }}
table {{ border-collapse: separate; border-spacing: 0; border: solid #0002; border-width: 1px 0 0 1px }}
th, td {{ padding: .35em .6em; text-align: left; border: solid #0002; border-width: 0 1px 1px 0 }}
aside {{ display: none }}
#stage {{ position: fixed; left: 50%; top: 50%; width: 1920px; height: 1080px; transform-origin: 0 0 }}
#stage > section {{ position: absolute; inset: 0; width: 1920px; height: 1080px; overflow: hidden; display: none }}
#stage > section.on {{ display: flex }}
.pageno::after {{ content: none }}
.pageno-static {{ font-size: 24px; color: inherit }}
#bar {{ position: fixed; left: 0; right: 0; bottom: 0; height: 4px; background: #ffffff14 }}
#bar i {{ display: block; height: 100%; background: #0057FF; transition: width 300ms cubic-bezier(.16,1,.3,1) }}
#hint {{ position: fixed; right: 16px; bottom: 14px; font: 13px/1 Inter, Arial, sans-serif; color: #ffffff80; transition: opacity 600ms }}
#notes {{ position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); width: min(900px, 92vw); max-height: 34vh; overflow: auto;
  background: #0D1530F2; color: #E6EDFF; border: 2px solid #0057FF; padding: 18px 22px; font: 18px/1.5 Inter, Arial, sans-serif; display: none }}
#notes.on {{ display: block }}
</style>
<style>{css}</style>
</head>
<body>
<main id="stage" aria-live="polite">
{chr(10).join(slides)}
</main>
<div id="notes" role="note"></div>
<div id="bar"><i></i></div>
<p id="hint">← → to move · N for notes · F for full screen</p>
<script>
(() => {{
  const slides = [...document.querySelectorAll('#stage > section')];
  const stage = document.getElementById('stage'), notes = document.getElementById('notes');
  const bar = document.querySelector('#bar i'), hint = document.getElementById('hint');
  let i = Math.max(0, Math.min(slides.length - 1, (parseInt(location.hash.slice(7)) || 1) - 1));
  const fit = () => {{
    const s = Math.min(innerWidth / 1920, innerHeight / 1080);
    stage.style.transform = `scale(${{s}}) translate(-50%, -50%)`;
  }};
  const show = (n) => {{
    i = Math.max(0, Math.min(slides.length - 1, n));
    slides.forEach((s, k) => s.classList.toggle('on', k === i));
    const aside = slides[i].querySelector('aside');
    notes.textContent = aside ? aside.textContent : 'No notes for this slide.';
    bar.style.width = `${{((i + 1) / slides.length) * 100}}%`;
    history.replaceState(null, '', `#slide-${{i + 1}}`);
    document.title = `${{i + 1}}/${{slides.length}} · {title}`;
  }};
  addEventListener('resize', fit);
  addEventListener('hashchange', () => {{ const n = parseInt(location.hash.slice(7)); if (n && n - 1 !== i) show(n - 1); }});
  addEventListener('keydown', (e) => {{
    if (['ArrowRight', 'PageDown', ' ', 'Enter'].includes(e.key)) show(i + 1);
    else if (['ArrowLeft', 'PageUp', 'Backspace'].includes(e.key)) show(i - 1);
    else if (e.key === 'Home') show(0);
    else if (e.key === 'End') show(slides.length - 1);
    else if (e.key.toLowerCase() === 'n') notes.classList.toggle('on');
    else if (e.key.toLowerCase() === 'f') document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
    else return;
    e.preventDefault();
  }});
  addEventListener('click', (e) => {{ if (!notes.contains(e.target)) show(e.clientX < innerWidth / 3 ? i - 1 : i + 1); }});
  let x0 = null;
  addEventListener('touchstart', (e) => {{ x0 = e.touches[0].clientX; }}, {{ passive: true }});
  addEventListener('touchend', (e) => {{
    if (x0 === null) return;
    const dx = e.changedTouches[0].clientX - x0; x0 = null;
    if (Math.abs(dx) > 40) show(dx < 0 ? i + 1 : i - 1);
  }});
  setTimeout(() => {{ hint.style.opacity = '0'; }}, 4000);
  fit(); show(i);
}})();
</script>
</body>
</html>
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page)
    print(f"Wrote {OUT.relative_to(ROOT)} ({len(slides)} slides, {counter} connectors)")


if __name__ == "__main__":
    main()
