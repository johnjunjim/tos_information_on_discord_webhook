from __future__ import annotations

import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import threading
import time
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

from src.tos_limit import LimitStage, fetch_limit_stages

ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_TTL_SECONDS = 120

_cached_stages: list[LimitStage] = []
_cached_at: float = 0.0


async def get_limit_stages_cached() -> list[LimitStage]:
    """Fetch limited-time stages with a short in-memory cache."""
    global _cached_stages, _cached_at
    now = time.monotonic()
    if _cached_stages and (now - _cached_at) < CACHE_TTL_SECONDS:
        return _cached_stages

    stages = await asyncio.to_thread(fetch_limit_stages)
    _cached_stages = stages
    _cached_at = now
    return stages


def build_stage_embed(stage: LimitStage) -> discord.Embed:
    """Build a Discord Embed for a single limited-time stage."""
    embed = discord.Embed(
        title=f"【限時關卡】{stage.activity} - {stage.stage}",
        url=stage.url,
        color=discord.Color.orange(),
    )
    if stage.open_time:
        embed.add_field(name="開放時間", value=stage.open_time, inline=False)
    if stage.waves_count:
        embed.add_field(name="關卡波數", value=f"共 {stage.waves_count} 波", inline=True)
    if stage.boss_preview:
        embed.add_field(name="王關 / 末波資訊", value=stage.boss_preview, inline=False)
    if stage.image_url:
        embed.set_image(url=stage.image_url)
    embed.set_footer(text="資料來源：神魔之塔資訊站 (tos-info.app/limit)")
    return embed


class StageSelect(discord.ui.Select):
    """Dropdown menu allowing users to pick a stage and view its details."""

    def __init__(self, stages: list[LimitStage]) -> None:
        self.stage_map = {s.stage_id: s for s in stages[:25]}
        options = [
            discord.SelectOption(
                label=f"{s.stage}"[:100],
                description=f"{s.activity} | {s.open_time}"[:100] if s.open_time else s.activity[:100],
                value=s.stage_id,
            )
            for s in stages[:25]
        ]
        super().__init__(
            placeholder="選擇要查看詳細資訊的關卡...",
            min_values=1,
            max_values=1,
            options=options,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        stage = self.stage_map.get(self.values[0])
        if not stage:
            await interaction.response.send_message("找不到該關卡資料，請重新查詢。", ephemeral=True)
            return
        await interaction.response.edit_message(content=None, embed=build_stage_embed(stage), view=self.view)


class StageSelectView(discord.ui.View):
    def __init__(self, stages: list[LimitStage]) -> None:
        super().__init__(timeout=180)
        self.add_item(StageSelect(stages))


class TosBot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        await self.tree.sync()
        print("Slash commands synced.")


bot = TosBot()


@bot.event
async def on_ready() -> None:
    print(f"Bot 已上線：{bot.user} (ID: {bot.user.id if bot.user else 'N/A'})")


@bot.tree.command(name="限時關卡", description="查詢神魔之塔資訊站目前開放與即將開放的限時關卡")
@app_commands.describe(關鍵字="輸入活動或關卡名稱關鍵字（留空則列出最新關卡供選擇）")
async def limit_command(interaction: discord.Interaction, 關鍵字: str = "") -> None:
    await interaction.response.defer(thinking=True)
    try:
        stages = await get_limit_stages_cached()
    except Exception as exc:
        await interaction.followup.send(f"取得關卡資料失敗：{exc}")
        return

    query = 關鍵字.strip().lower()
    if query:
        matched = [s for s in stages if query in f"{s.activity} {s.stage}".lower()]
    else:
        matched = stages[-25:][::-1]

    if not matched:
        await interaction.followup.send(f"找不到包含「{關鍵字}」的限時關卡。")
        return

    if len(matched) == 1:
        await interaction.followup.send(embed=build_stage_embed(matched[0]))
        return

    lines = [f"• **{s.activity}** - {s.stage}" + (f"（{s.open_time}）" if s.open_time else "") for s in matched[:15]]
    if len(matched) > 15:
        lines.append(f"……共找到 {len(matched)} 筆，請從下方選單選擇或縮小關鍵字。")

    embed = discord.Embed(
        title=f"限時關卡查詢結果（共 {len(matched)} 筆）" if query else "最新限時關卡列表（前 25 筆）",
        description="\n".join(lines)[:4000],
        color=discord.Color.blue(),
    )
    embed.set_footer(text="使用下方下拉選單可直接查看王關資訊與關卡圖")
    await interaction.followup.send(embed=embed, view=StageSelectView(matched))


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format: str, *args: object) -> None:
        return


def _start_health_server_if_needed() -> None:
    port_str = os.getenv("PORT", "").strip()
    if not port_str:
        return
    server = ThreadingHTTPServer(("0.0.0.0", int(port_str)), _HealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"Health server listening on port {port_str}")


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")
    token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("請設定環境變數 DISCORD_BOT_TOKEN")
    _start_health_server_if_needed()
    bot.run(token)


if __name__ == "__main__":
    main()
