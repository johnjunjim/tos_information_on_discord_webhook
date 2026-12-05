from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import feedparser
import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (compatible; TOS-Discord-Notifier/1.0)"
TAIPEI_TZ = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class FbPost:
    """Represents a Facebook post parsed from an RSS/Atom feed."""

    post_id: str
    title: str
    summary: str
    link: str
    published: str
    image_url: str | None


def _clean_html(raw_html: str) -> tuple[str, str | None]:
    if not raw_html:
        return "", None
    soup = BeautifulSoup(raw_html, "html.parser")
    img = soup.find("img", src=True)
    image_url = img["src"] if img else None
    text = soup.get_text("\n", strip=True)
    if len(text) > 1500:
        text = text[:1500] + "..."
    return text, image_url


def _extract_image(entry: feedparser.FeedParserDict, fallback_img: str | None) -> str | None:
    media = entry.get("media_content") or []
    if media and isinstance(media, list) and media[0].get("url"):
        return media[0]["url"]
    enclosures = entry.get("enclosures") or []
    for enc in enclosures:
        if str(enc.get("type", "")).startswith("image/") and enc.get("href"):
            return enc["href"]
    return fallback_img


def _format_published(entry: feedparser.FeedParserDict) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        dt_utc = datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
        dt_tw = dt_utc.astimezone(TAIPEI_TZ)
        return dt_tw.strftime("%Y/%m/%d %H:%M (UTC+8)")
    return str(entry.get("published", ""))


def fetch_fb_posts(rss_url: str, timeout: int = 20) -> list[FbPost]:
    """Fetch and parse Facebook posts from an RSS feed URL."""
    resp = requests.get(rss_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()

    feed = feedparser.parse(resp.content)
    posts: list[FbPost] = []
    for entry in feed.entries:
        link = entry.get("link", "")
        raw_id = entry.get("id") or link or entry.get("title", "")
        post_id = hashlib.sha256(str(raw_id).encode("utf-8")).hexdigest()[:16]

        raw_summary = entry.get("summary") or entry.get("description") or ""
        summary_text, html_img = _clean_html(raw_summary)
        image_url = _extract_image(entry, html_img)

        title = (entry.get("title") or "神魔之塔 Instagram 新動態").strip()
        if len(title) > 200:
            title = title[:200] + "..."

        posts.append(
            FbPost(
                post_id=post_id,
                title=title,
                summary=summary_text,
                link=link,
                published=_format_published(entry),
                image_url=image_url,
            )
        )

    return posts
