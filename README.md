# 神魔之塔 Discord 自動推播機器人

自動追蹤以下兩個來源並透過 Discord Webhook 推播到指定頻道：
1. **神魔之塔資訊站限時關卡**：[tos-info.app/limit](https://tos-info.app/limit)（包含活動名稱、關卡名稱、開放時間、波數、末波/王關摘要與關卡資訊圖預覽）
2. **神魔之塔 Facebook 官方粉絲團**：[facebook.com/tos.zh](https://www.facebook.com/tos.zh)（透過 RSS Feed 讀取最新貼文與圖片）

## 為什麼推薦用 GitHub Actions 掛載？
- **100% 免費且不會休眠**：Public Repository 的 GitHub Actions 排程免費（Private Repository 每月也有 2,000 分鐘免費額度）。
- **免資料庫、免租主機**：已推播過的紀錄直接保存在倉庫內的 `state.json`，每次偵測到新資料會自動 commit 更新。
- **Webhook 外觀與機器人相同**：可自訂名稱、Embed 卡片與大圖預覽，且不需維持 24 小時 WebSocket 連線。

---

## 快速部署步驟（GitHub Actions）

### 1. 建立 Discord Webhook
1. 打開你的 Discord 伺服器，進入想接收通知的頻道「編輯頻道」。
2. 選擇 **整合** → **Webhook** → **新 Webhook**。
3. 複製 **Webhook URL** 備用。

### 2. 取得神魔之塔 Facebook 的 RSS 網址（選填）
> ⚠️ **為什麼不直接爬 Facebook 網頁？**
> Facebook 對雲端伺服器 IP 有嚴格的登入牆與反爬蟲機制，直接在 GitHub Actions 爬取幾乎一定會失敗。
> 因此建議先將 `https://www.facebook.com/tos.zh` 轉成 RSS：
- **方法 A（最簡單）**：使用 [RSS.app](https://rss.app/) 等工具輸入 `https://www.facebook.com/tos.zh` 產生 RSS XML 連結。
- **方法 B（自架開源）**：若有自架 [RSSHub](https://docs.rsshub.app/)，可使用對應的 Facebook 路由產生 RSS 連結。

*(若暫時不設定 `FB_RSS_URL`，程式仍會正常推播 `tos-info.app/limit` 的新關資。)*

### 3. 上傳到 GitHub 並設定 Secrets
1. 將本專案上傳（Push）到你的 GitHub Repository。
2. 進入 Repository 的 **Settings** → **Secrets and variables** → **Actions** → **New repository secret**，新增：
   - `DISCORD_WEBHOOK_URL`：**必填**，貼上你的 Discord Webhook URL。
   - `FB_RSS_URL`：選填，貼上神魔之塔 FB 的 RSS XML 網址。
   - `DISCORD_LIMIT_WEBHOOK_URL`：選填，若想把「限時關卡」推播到不同頻道可單獨設定。
   - `DISCORD_FB_WEBHOOK_URL`：選填，若想把「FB 動態」推播到不同頻道可單獨設定。
3. 確認 **Settings** → **Actions** → **General** → **Workflow permissions** 已勾選 **Read and write permissions**（讓 Actions 能自動更新 `state.json`）。
4. 到 **Actions** 分頁，點選 `TOS Discord Notifier` → **Run workflow** 即可手動測試第一次推播！

> **防洗版設計**：首次執行時（`state.json` 為空），程式會自動記錄所有現存關卡/貼文，並僅推播**最新 1 筆**作為測試，不會一次洗版數十則舊訊息。

---

## 本機測試方式

```bash
pip install -r requirements.txt
python -m src.main --dry-run
```

若要實際發送測試訊息，請複製 `.env.example` 為 `.env` 並填入 `DISCORD_WEBHOOK_URL`，再執行：

```bash
python -m src.main
```

---

## 其他免費掛載平台（若未來想改成互動式斜線指令 Bot）
如果你未來需要 `/查詢關卡` 等即時互動指令，建議改用 `discord.py` 並部署在以下平台：
- **Koyeb / Render / Zeabur**：支援 Python 容器或背景 Worker，但免費方案通常有休眠或每月時數限制。
- **Oracle Cloud Always Free**：提供免費 ARM/AMD VPS，可 24 小時穩定運行（需綁定信用卡驗證）。
