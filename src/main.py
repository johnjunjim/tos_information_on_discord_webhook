from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from dotenv import load_dotenv

from src.discord_webhook import send_fb_post, send_gnn_news, send_limit_stage
from src.fb_feed import fetch_fb_posts
from src.gnn_feed import fetch_tos_gnn_news
from src.summarizer import summarize_gnn_news
from src.tos_limit import fetch_limit_stages

ROOT_DIR = Path(__file__).resolve().parent.parent
STATE_FILE = ROOT_DIR / "state.json"
MAX_HISTORY = 500


def load_state() -> dict[str, list[str]]:
    if not STATE_FILE.exists():
        return {"seen_limit_stages": [], "seen_fb_posts": [], "seen_gnn_news": []}
    content = STATE_FILE.read_text(encoding="utf-8").strip()
    if not content:
        return {"seen_limit_stages": [], "seen_fb_posts": [], "seen_gnn_news": []}
    data = json.loads(content)
    return {
        "seen_limit_stages": list(data.get("seen_limit_stages", [])),
        "seen_fb_posts": list(data.get("seen_fb_posts", [])),
        "seen_gnn_news": list(data.get("seen_gnn_news", [])),
    }


def save_state(state: dict[str, list[str]]) -> None:
    trimmed = {
        "seen_limit_stages": state["seen_limit_stages"][-MAX_HISTORY:],
        "seen_fb_posts": state["seen_fb_posts"][-MAX_HISTORY:],
        "seen_gnn_news": state["seen_gnn_news"][-MAX_HISTORY:],
    }
    with STATE_FILE.open("w", encoding="utf-8") as f:
        json.dump(trimmed, f, ensure_ascii=False, indent=2)
        f.write("\n")


def process_limit_stages(webhook_url: str, state: dict[str, list[str]], dry_run: bool) -> int:
    stages = fetch_limit_stages()
    seen = set(state["seen_limit_stages"])
    is_first_run = len(seen) == 0

    new_stages = [s for s in stages if s.stage_id not in seen]
    if not new_stages:
        print("[限時關卡] 目前沒有新關卡。")
        return 0

    if is_first_run:
        # 首次執行只推播最後 1 筆作為測試，避免一次洗版數十個舊關卡
        to_send = new_stages[-1:]
        print(f"[限時關卡] 首次執行，已記錄 {len(new_stages)} 筆現有關卡，僅推播最新 1 筆。")
    else:
        to_send = new_stages
        print(f"[限時關卡] 發現 {len(to_send)} 筆新關卡！")

    for stage in to_send:
        if dry_run:
            print(f"  [Dry-Run] {stage.activity} - {stage.stage} ({stage.open_time})")
        else:
            send_limit_stage(webhook_url, stage)

    state["seen_limit_stages"].extend(s.stage_id for s in new_stages)
    return len(to_send)


def process_fb_posts(webhook_url: str, rss_url: str, state: dict[str, list[str]], dry_run: bool) -> int:
    posts = fetch_fb_posts(rss_url)
    seen = set(state["seen_fb_posts"])
    is_first_run = len(seen) == 0

    # RSS 通常由新到舊排序，反轉成由舊到新推播
    new_posts = [p for p in reversed(posts) if p.post_id not in seen]
    if not new_posts:
        print("[FB 動態] 目前沒有新貼文。")
        return 0

    if is_first_run:
        to_send = new_posts[-1:]
        print(f"[FB 動態] 首次執行，已記錄 {len(new_posts)} 筆現有貼文，僅推播最新 1 筆。")
    else:
        to_send = new_posts
        print(f"[FB 動態] 發現 {len(to_send)} 筆新貼文！")

    for post in to_send:
        if dry_run:
            print(f"  [Dry-Run] {post.title}")
        else:
            send_fb_post(webhook_url, post)

    state["seen_fb_posts"].extend(p.post_id for p in new_posts)
    return len(to_send)


def process_gnn_news(webhook_url: str, state: dict[str, list[str]], dry_run: bool) -> int:
    news_list = fetch_tos_gnn_news()
    if not news_list:
        print("[GNN 新聞] 目前 RSS 內沒有標題含「神魔之塔」的新聞。")
        return 0

    seen = set(state["seen_gnn_news"])
    is_first_run = len(seen) == 0
    new_items = [n for n in reversed(news_list) if n.news_id not in seen]
    if not new_items:
        print("[GNN 新聞] 目前沒有新新聞。")
        return 0

    if is_first_run:
        to_send = new_items[-1:]
        print(f"[GNN 新聞] 首次執行，已記錄 {len(new_items)} 筆，僅推播最新 1 筆。")
    else:
        to_send = new_items
        print(f"[GNN 新聞] 發現 {len(to_send)} 筆新新聞！")

    for item in to_send:
        if dry_run:
            print(f"  [Dry-Run] {item.title}")
        else:
            short_desc = summarize_gnn_news(item.title, item.summary)
            send_gnn_news(webhook_url, item, short_description=short_desc)

    state["seen_gnn_news"].extend(n.news_id for n in new_items)
    return len(to_send)


def main() -> None:
    parser = argparse.ArgumentParser(description="神魔之塔 Discord 自動推播機器人")
    parser.add_argument("--dry-run", action="store_true", help="僅解析並印出結果，不實際發送 Discord 與寫入 state.json")
    args = parser.parse_args()

    load_dotenv(ROOT_DIR / ".env")
    default_webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
    limit_webhook = os.getenv("DISCORD_LIMIT_WEBHOOK_URL", "").strip() or default_webhook
    gnn_webhook = os.getenv("DISCORD_GNN_WEBHOOK_URL", "").strip() or default_webhook
    ig_webhook = (
        os.getenv("DISCORD_IG_WEBHOOK_URL", "").strip()
        or os.getenv("DISCORD_FB_WEBHOOK_URL", "").strip()
        or default_webhook
    )
    ig_rss_url = os.getenv("IG_RSS_URL", "").strip() or os.getenv("FB_RSS_URL", "").strip()

    if not args.dry_run and not (limit_webhook or gnn_webhook or ig_webhook):
        raise SystemExit("請設定 DISCORD_WEBHOOK_URL（或各自頻道的 Webhook URL）")

    state = load_state()

    if limit_webhook or args.dry_run:
        process_limit_stages(limit_webhook, state, args.dry_run)

    if gnn_webhook or args.dry_run:
        try:
            process_gnn_news(gnn_webhook, state, args.dry_run)
        except Exception as exc:
            print(f"[GNN 新聞] 抓取失敗（已略過）：{exc}")

    if ig_rss_url:
        if ig_webhook or args.dry_run:
            try:
                process_fb_posts(ig_webhook, ig_rss_url, state, args.dry_run)
            except Exception as exc:
                print(f"[IG 動態] 抓取失敗（已略過，不影響限時關卡推播）：{exc}")
    else:
        print("[IG 動態] 未設定 IG_RSS_URL，已略過（請參考 README 設定 RSS.app 或 RSSHub）。")

    if not args.dry_run:
        save_state(state)


if __name__ == "__main__":
    main()
