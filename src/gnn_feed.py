from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib

import feedparser
import requests
from bs4 import BeautifulSoup

GNN_RSS_URL = "https://gnn.gamer.com.tw/rss.xml"
DEFAULT_KEYWORD = "神魔之塔"
USER_AGENT = "Mozilla/5.0 (compatible; TOS-Discord-Notifier/1.0)"
TAIPEI_TZ = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class GnnNews:
    """Represents a filtered Bahamut GNN news article."""

    news_id: str
    title: str
    summary: str
    link: str
    published: str
    image_url: str | None


def _clean_summary(raw_html: str) -> tuple[str, str | None]:
    if not raw_html:
        return "", None
    soup = BeautifulSoup(raw_html, "html.parser")
    img = soup.find("img", src=True)
    image_url = img["src"] if img else None
    text = soup.get_text("\n", strip=True)
    if len(text) > 1000:
        text = text[:1000] + "..."
    return text, image_url


def _format_published(entry: feedparser.FeedParserDict) -> str:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if parsed:
        dt_utc = datetime.fromtimestamp(calendar.timegm(parsed), tz=timezone.utc)
        dt_tw = dt_utc.astimezone(TAIPEI_TZ)
        return dt_tw.strftime("%Y/%m/%d %H:%M (UTC+8)")
    return str(entry.get("published", ""))


def fetch_tos_gnn_news(keyword: str = DEFAULT_KEYWORD, timeout: int = 20) -> list[GnnNews]:
    """Fetch Bahamut GNN RSS and return articles whose title contains the keyword."""
    resp = requests.get(GNN_RSS_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()

    feed = feedparser.parse(resp.content)
    items: list[GnnNews] = []
    for entry in feed.entries:
        title = (entry.get("title") or "").strip()
        if keyword not in title:
            continue

        link = entry.get("link", "")
        raw_id = link or title
        news_id = hashlib.sha256(str(raw_id).encode("utf-8")).hexdigest()[:16]
        summary_text, image_url = _clean_summary(entry.get("summary") or entry.get("description") or "")

        items.append(
            GnnNews(
                news_id=news_id,
                title=title[:200],
                summary=summary_text,
                link=link,
                published=_format_published(entry),
                image_url=image_url,
            )
        )

    return items
