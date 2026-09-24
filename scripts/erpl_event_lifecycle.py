#!/usr/bin/env python3
"""ERPL automatic event lifecycle manager.

Discovers standard `.ue-gallery-card` entries from upcoming-events.html, keeps a
persistent registry, removes events from the Upcoming Events gallery after their
local end date, and publishes them as Dispatches without changing their original
URLs.

No third-party Python packages are required.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

TZ_NAME = "America/Edmonton"
REGISTRY_REL = Path("data/event-registry.json")
PUBLIC_EVENTS_REL = Path("data/events.js")
UPCOMING_REL = Path("upcoming-events.html")
DISPATCHES_REL = Path("dispatches.html")
HOME_REL = Path("index.html")

AUTO_DISPATCH_START = "<!-- ERPL AUTO EVENT DISPATCHES START -->"
AUTO_DISPATCH_END = "<!-- ERPL AUTO EVENT DISPATCHES END -->"
AUTO_HOME_START = "<!-- ERPL AUTO EVENT HOME DISPATCHES START -->"
AUTO_HOME_END = "<!-- ERPL AUTO EVENT HOME DISPATCHES END -->"
AUTO_STYLE_START = "<!-- ERPL AUTO EVENT ARCHIVE STYLE START -->"
AUTO_STYLE_END = "<!-- ERPL AUTO EVENT ARCHIVE STYLE END -->"
RIBBON_START = "<!-- ERPL ARCHIVE RIBBON START -->"
RIBBON_END = "<!-- ERPL ARCHIVE RIBBON END -->"

MONTHS = {m.lower(): i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1
)}

ARROW_SVG = ('<svg class="ui-arrow-svg ui-arrow-right" data-dir="right" viewBox="0 0 20 20" '
             'aria-hidden="true" focusable="false"><path d="M3 10H16M11 5L16 10L11 15"/></svg>')
ARROW_NE_SVG = ('<svg class="ui-arrow-svg ui-arrow-ne" data-dir="ne" viewBox="0 0 20 20" '
                'aria-hidden="true" focusable="false"><path d="M4 16L16 4M8 4H16V12"/></svg>')


class TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.parts)).strip()


def strip_tags(value: str) -> str:
    parser = TextExtractor()
    try:
        parser.feed(value)
        return html.unescape(parser.text())
    except Exception:
        return re.sub(r"<[^>]+>", "", value).strip()


def keep_inline_markup(value: str) -> str:
    """Keep only harmless emphasis markup from source prose."""
    value = re.sub(r"<(?!/?(?:em|strong)\b)[^>]+>", "", value, flags=re.I)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def attr(tag: str, name: str) -> str | None:
    m = re.search(rf"\b{re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag, re.I | re.S)
    return html.unescape(m.group(2)).strip() if m else None


def inner(block: str, class_name: str, tag: str | None = None) -> str:
    tag_rx = tag or r"[a-zA-Z0-9]+"
    m = re.search(
        rf"<({tag_rx})\b[^>]*class=[\"'][^\"']*\b{re.escape(class_name)}\b[^\"']*[\"'][^>]*>(.*?)</\1>",
        block, re.I | re.S,
    )
    return m.group(2).strip() if m else ""


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_if_changed(path: Path, text: str) -> bool:
    old = read(path) if path.exists() else None
    if old == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def load_registry(path: Path) -> dict:
    if not path.exists():
        return {"timezone": TZ_NAME, "events": []}
    try:
        data = json.loads(read(path))
        if not isinstance(data, dict) or not isinstance(data.get("events"), list):
            raise ValueError
        return data
    except Exception:
        raise SystemExit(f"Could not read event registry: {path}")


def parse_iso_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None


def infer_date(card: str, opening_tag: str) -> tuple[dt.date | None, dt.date | None]:
    explicit_start = attr(opening_tag, "data-erpl-start") or attr(opening_tag, "data-event-date")
    explicit_end = attr(opening_tag, "data-erpl-end")
    start = parse_iso_date(explicit_start)
    end = parse_iso_date(explicit_end)
    if start:
        return start, end or start

    month_text = strip_tags(inner(card, "month", "span"))
    day_text = strip_tags(inner(card, "day", "span"))
    index_text = strip_tags(inner(card, "index", "span"))
    mm = re.search(r"\b([A-Za-z]{3})\b", month_text)
    dd = re.search(r"\b(\d{1,2})\b", day_text)
    yy = re.search(r"\b(20\d{2})\b", index_text)
    if not (mm and dd and yy):
        return None, None
    month = MONTHS.get(mm.group(1).lower())
    if not month:
        return None, None
    try:
        start = dt.date(int(yy.group(1)), month, int(dd.group(1)))
        return start, end or start
    except ValueError:
        return None, None


def discover_cards(upcoming_html: str) -> list[dict]:
    section = re.search(
        r'(<section\b[^>]*aria-label=[\"\']Upcoming events in chronological order[\"\'][^>]*>)(.*?)(</section>)',
        upcoming_html, re.I | re.S,
    )
    if not section:
        raise SystemExit("Could not locate the Upcoming Events chronological gallery.")

    body = section.group(2)
    cards = []
    card_rx = re.compile(
        r'(<a\b[^>]*class=[\"\'][^\"\']*\bue-gallery-card\b[^\"\']*[\"\'][^>]*>.*?</a>)',
        re.I | re.S,
    )
    for m in card_rx.finditer(body):
        card = m.group(1).strip()
        open_tag = re.match(r"<a\b[^>]*>", card, re.I | re.S)
        if not open_tag:
            continue
        open_tag_text = open_tag.group(0)
        href = attr(open_tag_text, "href")
        if not href:
            continue
        archive_flag = (attr(open_tag_text, "data-erpl-archive") or "true").lower()
        event_id = attr(open_tag_text, "data-erpl-event-id") or Path(href).stem
        start, end = infer_date(card, open_tag_text)
        title_html = ""
        hm = re.search(r"<h3\b[^>]*>(.*?)</h3>", card, re.I | re.S)
        if hm:
            title_html = hm.group(1).strip()
        summary_html = ""
        sm = re.search(r"<p\b[^>]*class=[\"'][^\"']*\bsummary\b[^\"']*[\"'][^>]*>(.*?)</p>", card, re.I | re.S)
        if sm:
            summary_html = sm.group(1).strip()
        meta_html = inner(card, "meta", "p")
        eyebrow_html = inner(card, "eyebrow", "p")
        image_src = ""
        image_alt = ""
        im = re.search(r"<img\b[^>]*>", card, re.I | re.S)
        if im:
            image_src = attr(im.group(0), "src") or ""
            image_alt = attr(im.group(0), "alt") or ""
        tag_text = strip_tags(inner(card, "tag", "span"))
        month_label = strip_tags(inner(card, "month", "span"))
        day_label = strip_tags(inner(card, "day", "span"))
        relationship = attr(open_tag_text, "data-erpl-relationship") or "Community event / shared by ERPL"
        ticker = attr(open_tag_text, "data-erpl-ticker") or ""
        dispatch_title = attr(open_tag_text, "data-erpl-dispatch-title") or ""
        cards.append({
            "id": event_id,
            "original_url": href,
            "archive_enabled": archive_flag not in {"false", "0", "no"},
            "event_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else (start.isoformat() if start else None),
            "title_html": title_html,
            "title": strip_tags(title_html),
            "dispatch_title": dispatch_title,
            "summary_html": summary_html,
            "summary": strip_tags(summary_html),
            "meta_html": meta_html,
            "meta": strip_tags(meta_html),
            "eyebrow_html": eyebrow_html,
            "eyebrow": strip_tags(eyebrow_html),
            "image_src": image_src,
            "image_alt": image_alt,
            "tag": tag_text,
            "relationship": relationship,
            "ticker": ticker,
            "month_label": month_label,
            "day_label": day_label,
            "source_card_html": card,
        })
    return cards


def merge_registry(registry: dict, discovered: list[dict]) -> dict:
    existing = {e.get("id"): e for e in registry.get("events", []) if e.get("id")}
    for fresh in discovered:
        old = existing.get(fresh["id"], {})
        # The visible gallery renumbers remaining cards after old events leave.
        # Treat index-only changes as presentation changes, not editorial edits,
        # so the persistent registry stays byte-stable on routine daily runs.
        old_card = old.get("source_card_html") or ""
        fresh_card = fresh.get("source_card_html") or ""
        def _index_neutral(card: str) -> str:
            return re.sub(r'(<span\b[^>]*class=[\"\'][^>]*\bindex\b[^>]*>).*?(</span>)', r'\1INDEX / YEAR\2', card, count=1, flags=re.I | re.S)
        if old_card and _index_neutral(old_card) == _index_neutral(fresh_card):
            fresh["source_card_html"] = old_card
        preserved = {
            key: old.get(key)
            for key in ("dispatch_number", "archived_at", "created_at")
            if old.get(key) is not None
        }
        fresh.update(preserved)
        fresh["created_at"] = fresh.get("created_at") or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        existing[fresh["id"]] = fresh
    registry["timezone"] = TZ_NAME
    registry["events"] = sorted(
        existing.values(), key=lambda e: (e.get("event_date") or "9999-99-99", e.get("id", ""))
    )
    return registry


def event_date(e: dict) -> dt.date | None:
    return parse_iso_date(e.get("event_date"))


def end_date(e: dict) -> dt.date | None:
    return parse_iso_date(e.get("end_date")) or event_date(e)


def is_archived(e: dict, today: dt.date) -> bool:
    end = end_date(e)
    return bool(e.get("archive_enabled", True) and end and end < today)


def ticker_title(e: dict) -> str:
    if e.get("ticker"):
        return e["ticker"]
    d = event_date(e)
    date_part = d.strftime("%d %b").upper() if d else "EVENT"
    title = e.get("title") or "Event"
    title = re.sub(r"\s+", " ", title).strip()
    if len(title) > 46:
        title = title[:43].rstrip() + "…"
    return f"{date_part} / {title}"


def rebuild_upcoming(upcoming_html: str, registry: dict, today: dt.date) -> str:
    visible = [e for e in registry["events"] if not is_archived(e, today)]
    visible.sort(key=lambda e: (e.get("event_date") or "9999-99-99", e.get("id", "")))

    rendered_cards = []
    for i, e in enumerate(visible, 1):
        card = e.get("source_card_html") or ""
        # Renumber the small visual index without altering the event year.
        year = (event_date(e).year if event_date(e) else dt.date.today().year)
        card = re.sub(
            r"(<span\b[^>]*class=[\"'][^\"']*\bindex\b[^\"']*[\"'][^>]*>)\s*\d+\s*/\s*20\d{2}(</span>)",
            rf'\g<1>{i:02d} / {year}\2', card, count=1, flags=re.I,
        )
        rendered_cards.append(card)

    if rendered_cards:
        body = "\n\n    ".join(rendered_cards)
    else:
        body = ('<div class="ue-empty" style="padding:48px var(--pad);border-bottom:var(--rule)">'
                '<strong>No upcoming events are currently listed.</strong> '
                '<a href="dispatches.html">Browse recent Dispatches →</a></div>')

    upcoming_html, n = re.subn(
        r'(<section\b[^>]*aria-label=[\"\']Upcoming events in chronological order[\"\'][^>]*>).*?(</section>)',
        lambda m: m.group(1) + "\n    " + body + "\n  " + m.group(2),
        upcoming_html, count=1, flags=re.I | re.S,
    )
    if n != 1:
        raise SystemExit("Could not rebuild the Upcoming Events gallery.")

    count_label = f"{len(visible):02d} " + ("event" if len(visible) == 1 else "events")
    upcoming_html = re.sub(r"\b\d{1,2}\s+events?\b", count_label, upcoming_html, count=1, flags=re.I)

    tickers = [ticker_title(e) for e in visible]
    ticker_html = "\n      ".join(f"<span>{html.escape(t)}</span><b>◆</b>" for t in (tickers + tickers))
    if not ticker_html:
        ticker_html = '<span>NEW EVENTS / COMING SOON</span><b>◆</b><span>DISPATCH ARCHIVE / OPEN</span><b>◆</b>'
    upcoming_html = re.sub(
        r"(<div\b[^>]*class=[\"'][^\"']*\bue-ticker\b[^\"']*[\"'][^>]*>).*?(</div>)",
        lambda m: m.group(1) + "\n      " + ticker_html + "\n    " + m.group(2),
        upcoming_html, count=1, flags=re.I | re.S,
    )
    return upcoming_html


def remove_marker_block(text: str, start: str, end: str) -> str:
    return re.sub(re.escape(start) + r".*?" + re.escape(end), "", text, flags=re.S)


def set_marker_block(text: str, start: str, end: str, content: str, anchor_pattern: str) -> str:
    block = start + "\n" + content.rstrip() + "\n" + end
    rx = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if rx.search(text):
        return rx.sub(lambda _: block, text, count=1)
    anchor = re.search(anchor_pattern, text, re.I | re.S)
    if not anchor:
        raise SystemExit(f"Could not find insertion point for {start}")
    return text[:anchor.end()] + "\n" + block + text[anchor.end():]


def existing_max_dispatch_number(dispatches_html: str) -> int:
    clean = remove_marker_block(dispatches_html, AUTO_DISPATCH_START, AUTO_DISPATCH_END)
    nums = [int(x) for x in re.findall(r"<div\b[^>]*class=[\"'][^\"']*\bcard-num\b[^\"']*[\"'][^>]*>\s*(\d+)\s*</div>", clean, re.I)]
    return max(nums, default=0)


def assign_dispatch_numbers(registry: dict, dispatches_html: str, today: dt.date) -> None:
    next_num = existing_max_dispatch_number(dispatches_html) + 1
    archived = [e for e in registry["events"] if is_archived(e, today)]
    archived.sort(key=lambda e: (e.get("event_date") or "", e.get("id", "")))
    used = {int(e["dispatch_number"]) for e in archived if str(e.get("dispatch_number", "")).isdigit()}
    if used:
        next_num = max(next_num, max(used) + 1)
    for e in archived:
        if not str(e.get("dispatch_number", "")).isdigit():
            while next_num in used:
                next_num += 1
            e["dispatch_number"] = next_num
            used.add(next_num)
            next_num += 1
        if not e.get("archived_at"):
            e["archived_at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def dispatch_filename(e: dict) -> str:
    original = Path(e.get("original_url") or e.get("id") or "event").stem
    if original.startswith("upcoming-event-"):
        original = original[len("upcoming-event-"):]
    return f"dispatch-event-{original}.html"


def formatted_date(e: dict) -> str:
    d = event_date(e)
    return d.strftime("%B %-d, %Y") if d and sys.platform != "win32" else (d.strftime("%B %d, %Y").replace(" 0", " ") if d else "Date on event notice")


def formatted_short_date(e: dict) -> str:
    d = event_date(e)
    return d.strftime("%-d %b %Y") if d and sys.platform != "win32" else (d.strftime("%d %b %Y").lstrip("0") if d else "Event")


def dispatch_card(e: dict) -> str:
    num = int(e.get("dispatch_number") or 0)
    title = e.get("dispatch_title") or e.get("title") or "Event"
    summary = e.get("summary") or "An event preserved in the ERPL public archive."
    eyebrow = e.get("eyebrow") or e.get("tag") or "Event"
    image = e.get("image_src") or ""
    img_html = f'<img src="{html.escape(image, quote=True)}" alt="" loading="lazy">' if image else '<div class="auto-event-mark">EVENT</div>'
    return f'''<a class="dispatch-card auto-event" href="{html.escape(dispatch_filename(e), quote=True)}" data-erpl-event-id="{html.escape(e.get('id',''), quote=True)}">
    <div class="card-num">{num:02d}</div>
    <div class="card-copy">
      <div class="eyebrow">{html.escape(eyebrow)} / {html.escape(formatted_date(e))}</div>
      <h2>{html.escape(title)}</h2>
      <p>{html.escape(summary)}</p>
      <div class="open">Open event Dispatch {ARROW_SVG}</div>
    </div>
    <div class="card-art" aria-hidden="true">{img_html}<span class="auto-event-stamp">Event archive</span></div>
  </a>'''


def home_card(e: dict) -> str:
    title = e.get("dispatch_title") or e.get("title") or "Event"
    summary = e.get("summary") or "An event preserved in the ERPL public archive."
    return f'''<a class="dispatch reveal" href="{html.escape(dispatch_filename(e), quote=True)}" data-erpl-event-id="{html.escape(e.get('id',''), quote=True)}">
<div class="dispatch-date">{html.escape(formatted_short_date(e))}</div>
<div><h3>{html.escape(title)}</h3><p>{html.escape(summary)}</p></div>
<div class="dispatch-arrow">{ARROW_NE_SVG}</div>
</a>'''


AUTO_DISPATCH_STYLE = r'''
<style id="erpl-auto-event-archive-style">
.dispatch-card.auto-event .card-art{background:var(--paper2);min-height:180px;position:relative;overflow:hidden}
.dispatch-card.auto-event .card-art img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:saturate(.78) contrast(1.05);transform:scale(1.01)}
.dispatch-card.auto-event .card-art:after{content:"";position:absolute;inset:0;background:linear-gradient(135deg,transparent 45%,rgba(237,189,42,.72) 45% 57%,transparent 57%);mix-blend-mode:multiply;pointer-events:none}
.dispatch-card.auto-event .auto-event-stamp{position:absolute;right:16px;bottom:16px;z-index:2;background:var(--paper);border:var(--line);padding:7px 9px;font:700 .61rem/1.2 var(--mono);letter-spacing:.1em;text-transform:uppercase;color:var(--ink)}
.dispatch-card.auto-event .auto-event-mark{position:absolute;inset:0;display:grid;place-items:center;font:900 clamp(3rem,7vw,7rem)/1 var(--display);letter-spacing:-.06em;color:var(--blue)}
</style>'''.strip()


def update_dispatches(dispatches_html: str, registry: dict, today: dt.date) -> str:
    archived = [e for e in registry["events"] if is_archived(e, today)]
    archived.sort(key=lambda e: (e.get("event_date") or "", e.get("dispatch_number") or 0), reverse=True)
    content = "\n".join(dispatch_card(e) for e in archived)
    dispatches_html = set_marker_block(
        dispatches_html, AUTO_DISPATCH_START, AUTO_DISPATCH_END, content,
        r"<section\b[^>]*class=[\"'][^\"']*\bdispatch-grid\b[^\"']*[\"'][^>]*>"
    )
    style_block = AUTO_STYLE_START + "\n" + AUTO_DISPATCH_STYLE + "\n" + AUTO_STYLE_END
    style_rx = re.compile(re.escape(AUTO_STYLE_START) + r".*?" + re.escape(AUTO_STYLE_END), re.S)
    if style_rx.search(dispatches_html):
        dispatches_html = style_rx.sub(lambda _: style_block, dispatches_html, count=1)
    else:
        dispatches_html = dispatches_html.replace("</head>", style_block + "\n</head>", 1)
    return dispatches_html


def update_home(home_html: str, registry: dict, today: dt.date) -> str:
    """Mirror archived events into the Home-page Dispatch list when it exists.

    The current ERPL Home page no longer always contains the older `.dispatch-list`
    component. Home mirroring is therefore optional: the canonical archive remains
    dispatches.html, and a missing Home list must never stop the lifecycle.
    """
    archived = [e for e in registry["events"] if is_archived(e, today)]
    archived.sort(key=lambda e: (e.get("event_date") or "", e.get("dispatch_number") or 0), reverse=True)
    content = "\n".join(home_card(e) for e in archived)

    marker_rx = re.compile(re.escape(AUTO_HOME_START) + r".*?" + re.escape(AUTO_HOME_END), re.S)
    if marker_rx.search(home_html):
        block = AUTO_HOME_START + "\n" + content.rstrip() + "\n" + AUTO_HOME_END
        return marker_rx.sub(lambda _: block, home_html, count=1)

    anchor_pattern = r"<div\b[^>]*class=[\"'][^\"']*\bdispatch-list(?=\s|[\"'])[^\"']*[\"'][^>]*>"
    anchor = re.search(anchor_pattern, home_html, re.I | re.S)
    if not anchor:
        print("  Home page has no dispatch-list component; skipping optional Home-page archive mirror.")
        return home_html

    block = AUTO_HOME_START + "\n" + content.rstrip() + "\n" + AUTO_HOME_END
    return home_html[:anchor.end()] + "\n" + block + home_html[anchor.end():]


def extract_styles(dispatches_html: str) -> str:
    return "\n".join(re.findall(r"<style\b[^>]*>.*?</style>", dispatches_html, re.I | re.S))


def extract_header(dispatches_html: str) -> str:
    m = re.search(r"<header\b[^>]*class=[\"'][^\"']*\btopbar\b[^\"']*[\"'][^>]*>.*?</header>", dispatches_html, re.I | re.S)
    return m.group(0) if m else '<header class="topbar"><a href="index.html">ERPL</a><nav><a href="dispatches.html">Dispatches</a></nav></header>'


def extract_footer(dispatches_html: str) -> str:
    matches = re.findall(r"<footer\b[^>]*>.*?</footer>", dispatches_html, re.I | re.S)
    return matches[-1] if matches else '<footer><div>Ethnographic Research &amp; Practice Lab · Mount Royal University</div><div>Calgary / Treaty 7 Territory</div><div>Event Dispatch</div></footer>'


def source_context(root: Path, e: dict) -> list[str]:
    source = root / (e.get("original_url") or "")
    if not source.is_file():
        return []
    text = read(source)
    main = re.search(r"<main\b[^>]*>(.*?)</main>", text, re.I | re.S)
    body = main.group(1) if main else text
    paras = []
    for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.I | re.S):
        clean = keep_inline_markup(p)
        plain = strip_tags(clean)
        if len(plain) < 70:
            continue
        if plain in [strip_tags(x) for x in paras]:
            continue
        paras.append(clean)
        if len(paras) >= 4:
            break
    return paras


DETAIL_CSS = r'''
<style id="erpl-auto-dispatch-detail-style">
.auto-archive-band{display:grid;grid-template-columns:auto 1fr auto;gap:18px;align-items:center;padding:13px var(--pad);border-bottom:var(--line);background:var(--yellow);font:800 .67rem/1.35 var(--mono);letter-spacing:.09em;text-transform:uppercase}
.auto-detail-hero{display:grid;grid-template-columns:minmax(0,1.18fr) minmax(320px,.82fr);min-height:660px;border-bottom:var(--line)}
.auto-detail-copy{padding:clamp(56px,7vw,108px) var(--pad) 48px;display:flex;flex-direction:column;justify-content:space-between}
.auto-detail-copy h1{margin:28px 0 30px;font:900 clamp(4rem,8vw,9rem)/.76 var(--display);letter-spacing:-.07em;text-transform:uppercase;max-width:11ch}
.auto-detail-copy .standfirst{font-size:clamp(1.2rem,2vw,1.65rem);line-height:1.22;max-width:34ch;letter-spacing:-.02em}
.auto-detail-meta{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;margin-top:55px;font:700 .64rem/1.35 var(--mono);text-transform:uppercase;letter-spacing:.09em}
.auto-detail-meta strong{display:block;margin-top:5px;font:800 .9rem/1.3 var(--sans);text-transform:none;letter-spacing:0}
.auto-detail-art{position:relative;overflow:hidden;border-left:var(--line);background:var(--blue);min-height:660px}
.auto-detail-art img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;filter:saturate(.88) contrast(1.03)}
.auto-detail-art:after{content:"ARCHIVE";position:absolute;left:-2%;bottom:2%;font:900 clamp(5rem,12vw,13rem)/.7 var(--display);letter-spacing:-.08em;color:var(--yellow);mix-blend-mode:screen;transform:rotate(-7deg)}
.auto-marquee{overflow:hidden;background:var(--ink);color:var(--paper);border-bottom:var(--line);padding:10px var(--pad);font:750 .67rem/1 var(--mono);text-transform:uppercase;letter-spacing:.14em}
.auto-context{display:grid;grid-template-columns:minmax(220px,.34fr) minmax(0,.66fr);border-bottom:var(--line)}
.auto-context-aside{padding:38px var(--pad);border-right:var(--line);background:var(--paper2)}
.auto-context-aside h2{margin:0;font:900 clamp(2.4rem,5vw,5.5rem)/.82 var(--display);letter-spacing:-.055em;text-transform:uppercase}
.auto-context-body{padding:clamp(42px,6vw,80px) var(--pad)}
.auto-context-body p{max-width:72ch;font-size:1.03rem;line-height:1.65;margin:0 0 22px}
.auto-context-body .archive-note{padding:22px;border:var(--line);background:var(--yellow);margin-bottom:32px;max-width:72ch}
.auto-record{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));border-bottom:var(--line)}
.auto-record>div{padding:25px var(--pad);border-right:var(--line);font:700 .64rem/1.4 var(--mono);letter-spacing:.08em;text-transform:uppercase}
.auto-record>div:last-child{border-right:0}.auto-record strong{display:block;margin-top:7px;font:800 .95rem/1.35 var(--sans);text-transform:none;letter-spacing:0}
.auto-return{display:grid;grid-template-columns:1fr 1fr;border-bottom:var(--line)}
.auto-return a{padding:20px var(--pad);text-decoration:none;font:800 .68rem/1.2 var(--mono);letter-spacing:.1em;text-transform:uppercase}.auto-return a:last-child{text-align:right;border-left:var(--line)}.auto-return a:hover{background:var(--ink);color:var(--paper)}
@media(max-width:800px){.auto-detail-hero{grid-template-columns:1fr}.auto-detail-art{border-left:0;border-top:var(--line);min-height:450px}.auto-detail-meta{grid-template-columns:1fr}.auto-context{grid-template-columns:1fr}.auto-context-aside{border-right:0;border-bottom:var(--line)}.auto-record{grid-template-columns:1fr 1fr}.auto-record>div:nth-child(2){border-right:0}.auto-record>div{border-bottom:var(--line)}.auto-record>div:nth-last-child(-n+2){border-bottom:0}}
@media(max-width:520px){.auto-record{grid-template-columns:1fr}.auto-record>div{border-right:0!important;border-bottom:var(--line)!important}.auto-record>div:last-child{border-bottom:0!important}.auto-return{grid-template-columns:1fr}.auto-return a:last-child{text-align:left;border-left:0;border-top:var(--line)}}
</style>'''.strip()

RIBBON_CSS = r'''
<style id="erpl-archive-ribbon-style">
.erpl-archive-ribbon{padding:12px var(--pad,clamp(18px,3vw,48px));background:var(--yellow,#edbd2a);color:var(--ink,#10110f);border-bottom:1.5px solid var(--ink,#10110f);font:800 .68rem/1.35 var(--mono,monospace);letter-spacing:.08em;text-transform:uppercase}.erpl-archive-ribbon a{color:inherit;font-weight:900}
</style>'''.strip()


def generate_dispatch_page(root: Path, e: dict, dispatches_html: str) -> str:
    title = e.get("dispatch_title") or e.get("title") or "Event"
    summary = e.get("summary") or "An event preserved in the ERPL public archive."
    styles = extract_styles(dispatches_html)
    header = extract_header(dispatches_html)
    footer = extract_footer(dispatches_html)
    image = e.get("image_src") or ""
    art = f'<img src="{html.escape(image, quote=True)}" alt="{html.escape(e.get("image_alt") or title, quote=True)}">' if image else ""
    paras = source_context(root, e)
    if not paras:
        paras = [html.escape(summary)]
    context_html = "\n".join(f"<p>{p}</p>" for p in paras)
    page_title = html.escape(title)
    relationship = html.escape(e.get("relationship") or "Community event / shared by ERPL")
    meta = html.escape(e.get("meta") or "See original event notice")
    eyebrow = html.escape(e.get("eyebrow") or e.get("tag") or "Public event")
    original = html.escape(e.get("original_url") or "upcoming-events.html", quote=True)
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{page_title} — Dispatch — Ethnographic Research &amp; Practice Lab</title>
<meta name="description" content="Archived ERPL event Dispatch: {html.escape(summary, quote=True)}">
{styles}
{DETAIL_CSS}
</head>
<body>
<div class="shell">
{header}
<main>
<div class="auto-archive-band"><span>Event Dispatch</span><span>{relationship}</span><span>{html.escape(formatted_short_date(e))}</span></div>
<section class="auto-detail-hero">
  <div class="auto-detail-copy">
    <div>
      <div class="page-kicker">Dispatch {int(e.get('dispatch_number') or 0):02d} / {eyebrow}</div>
      <h1>{page_title}</h1>
      <p class="standfirst">{html.escape(summary)}</p>
    </div>
    <div class="auto-detail-meta">
      <div>Date<strong>{html.escape(formatted_date(e))}</strong></div>
      <div>Event details<strong>{meta}</strong></div>
      <div>Archive status<strong>Event has concluded</strong></div>
    </div>
  </div>
  <div class="auto-detail-art">{art}</div>
</section>
<div class="auto-marquee">EVENT ARCHIVE / PUBLIC MEMORY / NOTICE → RECORD / ERPL / MOUNT ROYAL UNIVERSITY /</div>
<section class="auto-context">
  <aside class="auto-context-aside"><div class="page-kicker">From notice to archive</div><h2>Event record</h2></aside>
  <div class="auto-context-body">
    <div class="archive-note"><strong>Archival note.</strong> This Dispatch preserves how the event was publicly announced. It does not, by itself, document attendance, reception, or outcomes. Those materials can be added later as the record grows.</div>
    {context_html}
  </div>
</section>
<section class="auto-record">
  <div>Format<strong>{eyebrow}</strong></div>
  <div>Date<strong>{html.escape(formatted_date(e))}</strong></div>
  <div>Relationship<strong>{relationship}</strong></div>
  <div>Source<strong><a href="{original}">Original event notice →</a></strong></div>
</section>
<nav class="auto-return" aria-label="Archive navigation"><a href="dispatches.html">← Dispatches archive</a><a href="upcoming-events.html">Upcoming Events →</a></nav>
</main>
{footer}
</div>
<script>
const menu=document.querySelector('.menu');const nav=document.querySelector('.nav');if(menu&&nav){{menu.addEventListener('click',()=>{{const o=nav.classList.toggle('open');menu.setAttribute('aria-expanded',String(o));}});}}
</script>
</body>
</html>'''


def update_source_ribbon(source_html: str, e: dict, archived: bool) -> str:
    has_ribbon = RIBBON_START in source_html and RIBBON_END in source_html
    if archived and has_ribbon:
        # Leave an already archived notice byte-for-byte untouched. This keeps
        # scheduled runs idempotent and preserves any manual edits nearby.
        return source_html
    if not archived:
        source_html = re.sub(r"\n?" + re.escape(RIBBON_START) + r".*?" + re.escape(RIBBON_END) + r"\n?", "\n", source_html, flags=re.S)
        source_html = re.sub(r"\n?" + re.escape(AUTO_STYLE_START) + r".*?" + re.escape(AUTO_STYLE_END) + r"\n?", "\n", source_html, flags=re.S)
        return source_html
    style = AUTO_STYLE_START + "\n" + RIBBON_CSS + "\n" + AUTO_STYLE_END
    if "</head>" in source_html:
        source_html = source_html.replace("</head>", style + "\n</head>", 1)
    ribbon = (f'{RIBBON_START}\n<div class="erpl-archive-ribbon">This event has concluded. '
              f'<a href="{html.escape(dispatch_filename(e), quote=True)}">View the archived Dispatch →</a></div>\n{RIBBON_END}')
    header_end = re.search(r"</header>", source_html, re.I)
    if header_end:
        source_html = source_html[:header_end.end()] + "\n" + ribbon + source_html[header_end.end():]
    else:
        body = re.search(r"<body\b[^>]*>", source_html, re.I)
        if body:
            source_html = source_html[:body.end()] + "\n" + ribbon + source_html[body.end():]
    return source_html


def generate_public_events_js(registry: dict, today: dt.date) -> str:
    public = []
    for e in registry["events"]:
        archived = is_archived(e, today)
        public.append({
            "id": e.get("id"),
            "title": e.get("title"),
            "name": e.get("title"),
            "date": e.get("event_date"),
            "start": e.get("event_date"),
            "startDate": e.get("event_date"),
            "end": e.get("end_date"),
            "endDate": e.get("end_date"),
            "time": e.get("meta"),
            "venue": e.get("meta"),
            "location": e.get("meta"),
            "type": e.get("eyebrow"),
            "category": e.get("eyebrow"),
            "summary": e.get("summary"),
            "tag": e.get("tag"),
            "relationship": e.get("relationship"),
            "status": "archived" if archived else "upcoming",
            "href": dispatch_filename(e) if archived else e.get("original_url"),
            "url": dispatch_filename(e) if archived else e.get("original_url"),
            "originalUrl": e.get("original_url"),
        })
    payload = json.dumps(public, ensure_ascii=False, indent=2)
    return ("// Generated by scripts/erpl_event_lifecycle.py — do not edit by hand.\n"
            f"window.ERPL_EVENTS = {payload};\n"
            "window.ERPL_EVENT_DATA = window.ERPL_EVENTS;\n"
            "window.ERPLEvents = window.ERPL_EVENTS;\n"
            "window.erplEvents = window.ERPL_EVENTS;\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".", help="ERPL repository root")
    ap.add_argument("--today", help="Override local date (YYYY-MM-DD), useful for testing")
    ap.add_argument("--regenerate-dispatches", action="store_true", help="Explicitly rebuild generated event Dispatch pages")
    args = ap.parse_args()
    root = Path(args.root).expanduser().resolve()
    upcoming_path = root / UPCOMING_REL
    dispatches_path = root / DISPATCHES_REL
    home_path = root / HOME_REL
    for p in (upcoming_path, dispatches_path, home_path):
        if not p.is_file():
            raise SystemExit(f"Required ERPL file not found: {p}")

    today = dt.date.fromisoformat(args.today) if args.today else dt.datetime.now(ZoneInfo(TZ_NAME)).date()
    upcoming_html = read(upcoming_path)
    dispatches_html = read(dispatches_path)
    home_html = read(home_path)

    registry_path = root / REGISTRY_REL
    registry = load_registry(registry_path)
    discovered = discover_cards(upcoming_html)
    registry = merge_registry(registry, discovered)
    assign_dispatch_numbers(registry, dispatches_html, today)

    # Build every proposed change in memory first. Nothing is written until all
    # parsing/rendering succeeds, so a layout mismatch cannot leave the site in a
    # half-updated state.
    new_upcoming = rebuild_upcoming(upcoming_html, registry, today)
    new_dispatches = update_dispatches(dispatches_html, registry, today)
    new_home = update_home(home_html, registry, today)

    proposed: dict[Path, str] = {
        upcoming_path: new_upcoming,
        dispatches_path: new_dispatches,
        home_path: new_home,
    }

    # Generate/archive detail pages and preserve old event URLs with a clear archive ribbon.
    for e in registry["events"]:
        archived = is_archived(e, today)
        source_path = root / (e.get("original_url") or "")
        if archived:
            out = root / dispatch_filename(e)
            if args.regenerate_dispatches or not out.exists():
                proposed[out] = generate_dispatch_page(root, e, new_dispatches)
        if source_path.is_file():
            source_text = read(source_path)
            proposed[source_path] = update_source_ribbon(source_text, e, archived)

    proposed[registry_path] = json.dumps(registry, ensure_ascii=False, indent=2) + "\n"
    proposed[root / PUBLIC_EVENTS_REL] = generate_public_events_js(registry, today)

    changed: list[str] = []
    for path, text in proposed.items():
        if write_if_changed(path, text):
            try:
                changed.append(str(path.relative_to(root)))
            except ValueError:
                changed.append(path.name)

    archived_n = len([e for e in registry["events"] if is_archived(e, today)])
    upcoming_n = len(registry["events"]) - archived_n
    print(f"ERPL event lifecycle: {today.isoformat()} ({TZ_NAME})")
    print(f"  Upcoming: {upcoming_n}")
    print(f"  Archived: {archived_n}")
    if changed:
        print("  Updated:")
        for p in changed:
            print(f"    - {p}")
    else:
        print("  No changes required.")


if __name__ == "__main__":
    main()
