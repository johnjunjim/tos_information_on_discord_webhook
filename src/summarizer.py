from __future__ import annotations

import os

from google import genai

SUMMARY_MODEL = "gemini-3.5-flash-lite"


def _fallback_summary(text: str, limit: int = 120) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return "（點擊標題查看完整新聞）"
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "..."


def summarize_gnn_news(title: str, body: str) -> str:
    """Summarize a GNN news article into 2-3 short lines using gemini-3.5-flash-lite."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or not body.strip():
        return _fallback_summary(body)

    prompt = (
        "請用繁體中文把以下《神魔之塔》巴哈姆特 GNN 新聞濃縮成 2 到 3 行重點摘要"
        "（總字數 120 字內），直接輸出重點內容即可，不要重複標題，也不要加多餘開場白。\n\n"
        f"標題：{title}\n"
        f"內文：{body}"
    )

    try:
        client = genai.Client(api_key=api_key)
        interaction = client.interactions.create(
            model=SUMMARY_MODEL,
            input=prompt,
            store=False,
        )
        summary = (interaction.output_text or "").strip()
        return summary or _fallback_summary(body)
    except Exception as exc:
        print(f"[Gemini 摘要] 呼叫失敗，改用截短預覽：{exc}")
        return _fallback_summary(body)
