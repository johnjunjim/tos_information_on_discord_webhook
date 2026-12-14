from __future__ import annotations

import re
import time
import requests

from src.fb_feed import FbPost
from src.gnn_feed import GnnNews
from src.tg_feed import TgPost
from src.tos_limit import LimitStage
from src.tos_news import NewsBundle


def _post_webhook(webhook_url: str, payload: dict) -> None:
    for attempt in range(3):
        resp = requests.post(webhook_url, json=payload, timeout=15)
        if resp.status_code == 429:
            retry_after = float(resp.json().get("retry_after", 2.0))
            time.sleep(retry_after + 0.5)
            continue
        resp.raise_for_status()
        time.sleep(0.8)
        return
    raise RuntimeError("Discord Webhook 連續觸發速率限制 (429)")


def send_limit_stage(webhook_url: str, stage: LimitStage) -> None:
    """Send a Discord embed for a new limited-time stage."""
    fields = []
    if stage.open_time:
        fields.append({"name": "開放時間", "value": stage.open_time, "inline": False})
    if stage.waves_count:
        fields.append({"name": "關卡波數", "value": f"共 {stage.waves_count} 波", "inline": True})
    if stage.boss_preview:
        fields.append({"name": "王關 / 末波資訊", "value": stage.boss_preview, "inline": False})

    embed: dict = {
        "title": f"【限時關卡】{stage.activity} - {stage.stage}",
        "url": stage.url,
        "color": 0xE67E22,
        "fields": fields,
        "footer": {"text": "資料來源：神魔之塔資訊站 (tos-info.app/limit)"},
    }
    if stage.image_url:
        embed["image"] = {"url": stage.image_url}

    payload = {
        "username": "神魔關資小幫手",
        "embeds": [embed],
    }
    _post_webhook(webhook_url, payload)


def send_fb_post(webhook_url: str, post: FbPost) -> None:
    """Send a Discord embed for a new Instagram post."""
    embed: dict = {
        "title": post.title,
        "url": post.link or "https://www.instagram.com/tos_zh/",
        "description": post.summary or "（點擊標題查看完整貼文）",
        "color": 0xE1306C,
        "footer": {"text": "資料來源：神魔之塔 Instagram (@tos_zh)"},
    }
    if post.published:
        embed["fields"] = [{"name": "發布時間", "value": post.published, "inline": False}]
    if post.image_url:
        embed["image"] = {"url": post.image_url}

    payload = {
        "username": "神魔 IG 動態小幫手",
        "embeds": [embed],
    }
    _post_webhook(webhook_url, payload)


def send_gnn_news(webhook_url: str, news: GnnNews, short_description: str | None = None) -> None:
    """Send a Discord embed for a new Bahamut GNN Tower of Saviors article."""
    description = short_description if short_description is not None else news.summary
    embed: dict = {
        "title": news.title,
        "url": news.link or "https://gnn.gamer.com.tw/",
        "description": description or "（點擊標題查看完整新聞）",
        "color": 0x11AAC1,
        "footer": {"text": "資料來源：巴哈姆特 GNN 新聞網（摘要由 Gemini 3.5 Flash-Lite 生成）"},
    }
    if news.published:
        embed["fields"] = [{"name": "發布時間", "value": news.published, "inline": False}]
    if news.image_url:
        embed["image"] = {"url": news.image_url}

    payload = {
        "username": "神魔 GNN 情報小幫手",
        "embeds": [embed],
    }
    _post_webhook(webhook_url, payload)


def _split_markdown(text: str, max_len: int = 3900) -> list[str]:
    if len(text) <= max_len:
        return [text]

    # Prefer splitting at `### ● ` skill boundaries so a skill is never cut in half
    sections = re.split(r"(?=\n### ● )", text)
    chunks: list[str] = []
    current = ""
    for sec in sections:
        candidate = (current + sec) if current else sec.lstrip("\n")
        if len(candidate) <= max_len:
            current = candidate
            continue
        if current:
            chunks.append(current.strip())
            current = ""
        if len(sec.lstrip("\n")) <= max_len:
            current = sec.lstrip("\n")
        else:
            # Fallback: split oversized single section by lines
            line_buf: list[str] = []
            buf_len = 0
            for line in sec.lstrip("\n").splitlines():
                add_len = len(line) + (1 if line_buf else 0)
                if line_buf and buf_len + add_len > max_len:
                    chunks.append("\n".join(line_buf))
                    line_buf = [line]
                    buf_len = len(line)
                else:
                    line_buf.append(line)
                    buf_len += add_len
            if line_buf:
                current = "\n".join(line_buf)
    if current.strip():
        chunks.append(current.strip())
    return chunks


def send_tos_news_bundle(webhook_url: str, bundle: dict) -> None:
    """Send one bundled official TOS press release section (splitting only if >3900 chars)."""
    heading = str(bundle.get("heading", "官方新聞稿"))[:240]
    body = str(bundle.get("markdown_body", "")).strip() or "（點擊標題查看完整新聞稿）"
    url = str(bundle.get("post_url", "https://towerofsaviors.com/"))
    published = str(bundle.get("published", ""))
    image_url = bundle.get("image_url")
    idx = bundle.get("index", 1)
    total = bundle.get("total", 1)

    chunks = _split_markdown(body, max_len=3900)
    for part_i, chunk in enumerate(chunks, start=1):
        suffix = f" ({part_i}/{len(chunks)})" if len(chunks) > 1 else ""
        embed: dict = {
            "title": f"【官方新聞稿 {idx}/{total}】{heading}{suffix}"[:256],
            "url": url,
            "description": chunk,
            "color": 0xF1C40F,
            "footer": {"text": f"資料來源：神魔之塔官方網站新聞稿｜{published}" if published else "資料來源：神魔之塔官方網站新聞稿"},
        }
        if part_i == 1 and image_url:
            embed["image"] = {"url": image_url}
        payload = {
            "username": "神魔官方新聞稿小幫手",
            "embeds": [embed],
        }
        _post_webhook(webhook_url, payload)


def send_tg_post(webhook_url: str, post: TgPost) -> None:
    """Send a Discord embed for a new Telegram channel post."""
    embed: dict = {
        "title": post.title,
        "url": post.link,
        "description": post.text or "（點擊標題查看完整貼文）",
        "color": 0x229ED9,
        "footer": {"text": "資料來源：神魔之塔 Telegram 頻道 (@tos_tg)"},
    }
    if post.published:
        embed["fields"] = [{"name": "發布時間", "value": post.published, "inline": False}]
    if post.image_url:
        embed["image"] = {"url": post.image_url}

    payload = {
        "username": "神魔 TG 動態小幫手",
        "embeds": [embed],
    }
    _post_webhook(webhook_url, payload)
