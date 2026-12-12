from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import re

import feedparser
import requests
from bs4 import BeautifulSoup, Tag

TOS_NEWS_RSS_URL = "https://towerofsaviors.com/category/%e6%96%b0%e8%81%9e%e7%a8%bf/feed/"
USER_AGENT = "Mozilla/5.0 (compatible; TOS-Discord-Notifier/1.0)"
TAIPEI_TZ = timezone(timedelta(hours=8))

# Symbols from official TOS press releases paired with indentation.
# Keep skill effects in crisp normal text (NOT `-# `, which Discord renders dim grey).
_SYMBOL_INDENT = {
    "◆": "",
    "▍": "　",
    "▶": "　　",
    "▷": "　　　",
}

_SKILL_KEYWORDS = ("隊長技能", "隊伍技能", "主動技能", "羈絆能力")


@dataclass(frozen=True)
class NewsBundle:
    """One logical Discord notification chunk (e.g., a character's full skill set or an event section)."""

    bundle_id: str
    post_url: str
    post_title: str
    published: str
    heading: str
    markdown_body: str
    image_url: str | None


def _format_published(entry: feedparser.FeedParserDict) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        dt_utc = datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
        dt_tw = dt_utc.astimezone(TAIPEI_TZ)
        return dt_tw.strftime("%Y/%m/%d %H:%M (UTC+8)")
    return str(entry.get("published", ""))


def _format_symbol_line(sym: str, text: str) -> str:
    indent = _SYMBOL_INDENT[sym]
    if sym == "◆":
        return f"{sym} **{text}**"
    return f"{indent}{sym} {text}"


def _format_skill_lines(lines: list[str]) -> str:
    """Format skill lines: ◆ bold normal size; ▍/▶/▷ smaller subtext with symbols; plain text normal."""
    out: list[str] = []
    pending_symbol: str | None = None

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line in _SYMBOL_INDENT:
            pending_symbol = line
            continue

        if pending_symbol:
            out.append(_format_symbol_line(pending_symbol, line))
            pending_symbol = None
            continue

        matched_sym = next((sym for sym in _SYMBOL_INDENT if line.startswith(sym)), None)
        if matched_sym:
            rest = line[len(matched_sym):].strip()
            out.append(_format_symbol_line(matched_sym, rest))
        elif line.startswith(("*", "※")):
            out.append(f"-# {line}")
        else:
            out.append(line)

    return "\n".join(out)


def _format_table(table: Tag, section_heading: str) -> str:
    rows = table.find_all("tr")
    if not rows:
        return ""

    parsed_rows: list[list[str]] = []
    for tr in rows:
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        parsed_rows.append([c.get_text("\n", strip=True) for c in cells])

    if not parsed_rows:
        return ""

    header = [c.replace("\n", " ").strip() for c in parsed_rows[0]]

    # 1. 隊伍技能 table: [發動條件, 隊伍技能]
    if "隊伍技能" in section_heading or (len(header) >= 2 and "發動條件" in header[0]):
        start = 1 if ("發動條件" in header[0] or "隊伍技能" in " ".join(header)) else 0
        blocks: list[str] = []
        for row in parsed_rows[start:]:
            if len(row) >= 2:
                cond = " ".join(row[0].splitlines()).strip()
                effect = _format_skill_lines(row[1].splitlines())
                block = f"> **發動條件**：{cond}\n{effect}" if cond else effect
            else:
                block = _format_skill_lines(row[0].splitlines())
            if block.strip():
                blocks.append(block)
        return "\n\n".join(blocks)

    # 2. 羈絆能力 table: [角色, 解鎖條件, 羈絆能力]
    if "羈絆能力" in section_heading or (len(header) >= 3 and "解鎖條件" in header[1]):
        start = 1 if ("解鎖條件" in " ".join(header) or "羈絆能力" in " ".join(header)) else 0
        lines: list[str] = []
        for row in parsed_rows[start:]:
            if len(row) >= 3:
                char = " ".join(row[0].splitlines()).strip()
                unlock = " ".join(row[1].splitlines()).strip()
                effect = " ".join(row[2].splitlines()).strip()
                lines.append(f"- **`{char}`**｜解鎖：{unlock}\n　→ {effect}")
            else:
                lines.append(" / ".join(" ".join(c.splitlines()).strip() for c in row if c.strip()))
        return "\n".join(lines)

    # 3. 龍刻武裝 or general key/value tables
    out: list[str] = []
    for row in parsed_rows:
        cleaned = [" ".join(c.splitlines()).strip() for c in row if c.strip()]
        if not cleaned:
            continue
        if len(cleaned) == 1:
            # Check if the single cell actually contains ◆/▍/▶/▷ skill syntax
            if any(sym in row[0] for sym in _SYMBOL_INDENT):
                out.append(_format_skill_lines(row[0].splitlines()))
            else:
                out.append(f"**{cleaned[0]}**" if len(cleaned[0]) <= 20 else cleaned[0])
        elif len(cleaned) == 2:
            if any(sym in row[1] for sym in _SYMBOL_INDENT):
                out.append(f"**{cleaned[0]}**\n{_format_skill_lines(row[1].splitlines())}")
            else:
                out.append(f"**{cleaned[0]}**：{cleaned[1]}")
        else:
            out.append(" ｜ ".join(cleaned))
    return "\n".join(out)


def _extract_sections(article: Tag) -> list[tuple[str, list[str], str | None]]:
    """Split an article into (● heading, formatted blocks, first image url) sections."""
    sections: list[tuple[str, list[str], str | None]] = []
    current_heading = ""
    current_blocks: list[str] = []
    current_img: str | None = None

    def _flush() -> None:
        if current_heading and (current_blocks or current_img):
            sections.append((current_heading, current_blocks.copy(), current_img))

    for node in article.find_all(["p", "h1", "h2", "h3", "h4", "table", "figure", "img", "ul", "ol"], recursive=True):
        # Skip nested nodes already handled by an ancestor table/list/figure
        if node.name != "table" and node.find_parent("table"):
            continue
        if node.name in ("p", "img") and node.find_parent(["ul", "ol"]):
            continue
        if node.name == "img" and node.find_parent(["figure", "p", "h1", "h2", "h3", "h4"]):
            continue

        if node.name in ("img", "figure"):
            img = node if node.name == "img" else node.find("img")
            if img:
                src = img.get("src") or img.get("data-src")
                if src and not current_img:
                    current_img = src
            continue

        if node.name == "table":
            if not current_heading:
                continue
            formatted = _format_table(node, current_heading)
            if formatted:
                current_blocks.append(formatted)
            if not current_img:
                img = node.find("img")
                if img:
                    src = img.get("src") or img.get("data-src")
                    if src:
                        current_img = src
            continue

        if node.name in ("ul", "ol"):
            if not current_heading:
                continue
            li_lines = [f"- {li.get_text(' ', strip=True)}" for li in node.find_all("li", recursive=False) if li.get_text(strip=True)]
            if li_lines:
                current_blocks.append("\n".join(li_lines))
            continue

        text = node.get_text("\n", strip=True)
        if not text:
            img = node.find("img")
            if img:
                src = img.get("src") or img.get("data-src")
                if src and not current_img:
                    current_img = src
            continue

        if text.startswith("●"):
            _flush()
            first_line, *rest = text.splitlines()
            current_heading = first_line.strip()
            current_blocks = []
            if rest:
                current_blocks.append(_format_skill_lines(rest))
            current_img = None
            img = node.find("img")
            if img:
                src = img.get("src") or img.get("data-src")
                if src:
                    current_img = src
            continue

        if not current_heading:
            continue

        is_skill_sec = any(k in current_heading for k in _SKILL_KEYWORDS)
        if is_skill_sec:
            current_blocks.append(_format_skill_lines(text.splitlines()))
        else:
            # Keep normal paragraphs (stage info, recharge events, rewards) readable at normal size
            current_blocks.append("\n".join(line.strip() for line in text.splitlines() if line.strip()))

        if not current_img:
            img = node.find("img")
            if img:
                src = img.get("src") or img.get("data-src")
                if src:
                    current_img = src

    _flush()
    return sections


def _character_key(heading: str) -> str | None:
    """Return character name if heading is a skill/bond section, else None."""
    clean = heading.lstrip("●").strip()
    if "──" in clean:
        left, right = [part.strip() for part in clean.split("──", 1)]
        if any(k in right for k in _SKILL_KEYWORDS):
            return left
    if clean in ("羈絆能力", "隊伍技能"):
        return "__ATTACH_PREV__"
    return None


def _bundle_sections(
    post_url: str,
    post_title: str,
    published: str,
    sections: list[tuple[str, list[str], str | None]],
) -> list[NewsBundle]:
    """Group each character's leader/team/active skills + bond into one bundle; keep all others separate."""
    grouped: list[tuple[str, list[tuple[str, list[str]]], str | None]] = []
    last_char_name: str | None = None

    for heading, blocks, img in sections:
        char_key = _character_key(heading)
        if char_key == "__ATTACH_PREV__" and grouped and last_char_name:
            prev_title, prev_parts, prev_img = grouped[-1]
            prev_parts.append((heading, blocks))
            grouped[-1] = (prev_title, prev_parts, prev_img or img)
            continue

        if char_key:
            if grouped and grouped[-1][0] == char_key:
                prev_title, prev_parts, prev_img = grouped[-1]
                prev_parts.append((heading, blocks))
                grouped[-1] = (prev_title, prev_parts, prev_img or img)
            else:
                grouped.append((char_key, [(heading, blocks)], img))
            last_char_name = char_key
        else:
            clean_title = heading.lstrip("●").strip()
            grouped.append((clean_title, [(heading, blocks)], img))
            last_char_name = None

    bundles: list[NewsBundle] = []
    for idx, (group_title, parts, img) in enumerate(grouped, start=1):
        md_blocks: list[str] = []
        for heading, blocks in parts:
            sub = heading.lstrip("●").strip()
            if "──" in sub:
                sub = sub.split("──", 1)[1].strip()
            formatted = "\n\n".join(b for b in blocks if b.strip())
            if len(parts) > 1:
                md_blocks.append(f"### ● {sub}\n{formatted}")
            else:
                md_blocks.append(formatted)

        body = "\n\n".join(b for b in md_blocks if b.strip())
        raw_id = f"{post_url}|{idx}|{group_title}"
        bundle_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:16]
        bundles.append(
            NewsBundle(
                bundle_id=bundle_id,
                post_url=post_url,
                post_title=post_title,
                published=published,
                heading=group_title,
                markdown_body=body,
                image_url=img,
            )
        )

    return bundles


def fetch_latest_press_releases(max_posts: int = 1, timeout: int = 20) -> list[tuple[str, str, list[NewsBundle]]]:
    """Fetch latest official TOS press releases and return (post_id, post_title, bundles)."""
    resp = requests.get(TOS_NEWS_RSS_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    feed = feedparser.parse(resp.content)

    results: list[tuple[str, str, list[NewsBundle]]] = []
    for entry in feed.entries[:max_posts]:
        url = entry.get("link", "")
        title = re.sub(r"\s+", " ", (entry.get("title") or "").strip())
        published = _format_published(entry)
        post_id = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]

        page = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        page.raise_for_status()
        soup = BeautifulSoup(page.text, "html.parser")
        article = soup.select_one("article .entry-content") or soup.select_one(".entry-content") or soup.select_one("article")
        if not article:
            continue

        sections = _extract_sections(article)
        bundles = _bundle_sections(url, title, published, sections)
        results.append((post_id, title, bundles))

    return results
