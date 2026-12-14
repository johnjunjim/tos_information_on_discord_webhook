from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re

import requests
from bs4 import BeautifulSoup

TG_CHANNEL_URL = "https://t.me/s/tos_tg"
USER_AGENT = "Mozilla/5.0 (compatible; TOS-Discord-Notifier/1.0)"
TAIPEI_TZ = timezone(timedelta(hours=8))
_BG_URL_RE = re.compile(r"background-image:\s*url\(['\"]?(https?://[^'\")]+)['\"]?\)")


@dataclass(frozen=True)
class TgPost:
    """Represents a post parsed from Telegram's public web channel preview."""

    post_id: str
    title: str
    text: str
    link: str
    published: str
    image_url: str | None


def _format_iso_tw(dt_str: str) -> str:
    if not dt_str:
        return ""
    try:
        dt = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
        return dt.astimezone(TAIPEI_TZ).strftime("%Y/%m/%d %H:%M (UTC+8)")
    except ValueError:
        return dt_str


def _extract_title(text: str) -> str:
    for line in text.splitlines():
        clean = line.strip()
        if clean:
            return clean[:120] + ("..." if len(clean) > 120 else "")
    return "神魔之塔 Telegram 最新動態"


def fetch_tg_posts(channel_url: str = TG_CHANNEL_URL, timeout: int = 20) -> list[TgPost]:
    """Fetch and parse posts from Telegram public channel preview (t.me/s/...)."""
    resp = requests.get(channel_url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    resp.raise_for_status()
    resp.encoding = "utf-8"

    soup = BeautifulSoup(resp.text, "html.parser")
    posts: list[TgPost] = []
    for wrap in soup.select(".tgme_widget_message_wrap"):
        msg = wrap.select_one(".tgme_widget_message")
        if not msg:
            continue
        post_id = (msg.get("data-post") or "").strip()
        if not post_id:
            continue

        text_el = wrap.select_one(".tgme_widget_message_text")
        text = text_el.get_text("\n", strip=True) if text_el else ""
        if len(text) > 1800:
            text = text[:1800] + "..."

        photo_el = wrap.select_one(".tgme_widget_message_photo_wrap")
        image_url: str | None = None
        if photo_el:
            match = _BG_URL_RE.search(photo_el.get("style", ""))
            if match:
                image_url = match.group(1)

        if not text and not image_url:
            continue

        time_el = wrap.select_one("time[datetime]")
        published = _format_iso_tw(time_el.get("datetime", "") if time_el else "")
        link = f"https://t.me/{post_id}"

        posts.append(
            TgPost(
                post_id=post_id,
                title=_extract_title(text),
                text=text,
                link=link,
                published=published,
                image_url=image_url,
            )
        )

    return posts
