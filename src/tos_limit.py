from __future__ import annotations

from dataclasses import dataclass
import hashlib
import requests
from bs4 import BeautifulSoup, Tag

TOS_LIMIT_URL = "https://tos-info.app/limit"
USER_AGENT = "Mozilla/5.0 (compatible; TOS-Discord-Notifier/1.0)"


@dataclass(frozen=True)
class LimitStage:
    """Represents a single limited-time stage parsed from tos-info.app/limit."""

    stage_id: str
    activity: str
    stage: str
    open_time: str
    waves_count: int
    boss_preview: str
    image_url: str | None
    url: str = TOS_LIMIT_URL


def _make_stage_id(activity: str, stage: str, open_time: str) -> str:
    raw = f"{activity}|{stage}|{open_time}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _extract_boss_preview(stage_section: Tag) -> str:
    h4_tags = stage_section.find_all("h4", recursive=False)
    if not h4_tags:
        return ""
    last_h4 = h4_tags[-1]
    ul = last_h4.find_next_sibling("ul")
    if not ul:
        return last_h4.get_text(strip=True)

    items = [li.get_text(" ", strip=True) for li in ul.find_all("li", recursive=False)]
    preview = f"{last_h4.get_text(strip=True)}\n" + "\n".join(f"• {item}" for item in items)
    return preview[:600] + ("..." if len(preview) > 600 else "")


def parse_limit_html(html: str) -> list[LimitStage]:
    """Parse limited-time stages from the SSR #pre-data block of tos-info.app/limit."""
    soup = BeautifulSoup(html, "html.parser")
    pre_data = soup.find("div", id="pre-data")
    if not pre_data:
        raise ValueError("找不到 #pre-data 區塊，網站結構可能已變更")

    stages: list[LimitStage] = []
    for activity_section in pre_data.find_all("section", recursive=False):
        h2 = activity_section.find("h2", recursive=False)
        activity_name = h2.get_text(strip=True) if h2 else "限時活動"

        stage_sections = activity_section.find_all("section", recursive=False)
        if not stage_sections:
            continue

        for stage_section in stage_sections:
            h3 = stage_section.find("h3", recursive=False)
            stage_name = h3.get_text(strip=True) if h3 else activity_name

            open_time = ""
            image_url: str | None = None
            for p in stage_section.find_all("p", recursive=False):
                text = p.get_text(strip=True)
                if text.startswith("開放時間"):
                    open_time = text.removeprefix("開放時間").strip()
                link = p.find("a", href=True)
                if link and "img.tos-info.app" in link["href"]:
                    image_url = link["href"]

            waves_count = len(stage_section.find_all("h4", recursive=False))
            boss_preview = _extract_boss_preview(stage_section)
            stage_id = _make_stage_id(activity_name, stage_name, open_time)

            stages.append(
                LimitStage(
                    stage_id=stage_id,
                    activity=activity_name,
                    stage=stage_name,
                    open_time=open_time,
                    waves_count=waves_count,
                    boss_preview=boss_preview,
                    image_url=image_url,
                )
            )

    return stages


def fetch_limit_stages(timeout: int = 20) -> list[LimitStage]:
    """Fetch and parse limited-time stages from tos-info.app/limit."""
    resp = requests.get(
        TOS_LIMIT_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return parse_limit_html(resp.text)
