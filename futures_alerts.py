import os
import json
import time
import requests
from dotenv import load_dotenv
from typing import Dict, Any

load_dotenv()

class Settings:
    def __init__(self):
        self.bot_name = os.getenv("BOT_NAME", "ALPHA ⚡️ FUTURES - HL")
        self.token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID")
        self.state_file = "hl_state.json"
        self.min_score = float(os.getenv("HL_TIER2_MIN", "5.5"))
        self.cooldown = int(os.getenv("REPEAT_ALERT_COOLDOWN_SEC", "1800"))
        self.max_alerts = int(os.getenv("MAX_ALERTS_PER_SIGNAL", "2"))

def load_alert_settings():
    return Settings()

def send_text(msg: str, s: Settings):
    if not s.token:
        print("\n" + msg + "\n")
        return
    try:
        requests.post(f"https://api.telegram.org/bot{s.token}/sendMessage", json={
            "chat_id": s.chat_id,
            "text": msg,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }, timeout=10)
    except Exception as e:
        print("Text send failed:", e)

def send_photo(photo_url: str, caption: str, s: Settings):
    if not s.token:
        print("\n[PHOTO PREVIEW]\n" + caption + "\n")
        return
    try:
        requests.post(f"https://api.telegram.org/bot{s.token}/sendPhoto", json={
            "chat_id": s.chat_id,
            "photo": photo_url,
            "caption": caption,
            "parse_mode": "Markdown",
            "disable_web_page_preview": True
        }, timeout=15)
    except Exception as e:
        print("Photo send failed:", e)
        send_text(caption, s)  # fallback to text if photo fails

def load_state(s: Settings) -> dict:
    try:
        with open(s.state_file) as f:
            return json.load(f)
    except:
        return {}

def save_state(state: dict, s: Settings):
    try:
        with open(s.state_file, "w") as f:
            json.dump(state, f, indent=2)
    except:
        pass

def handle_futures_alert(coin: str, signal: Dict[str, Any], settings: Settings):
    if signal["score"] < settings.min_score:
        return

    side = signal["side"]
    arrow = "🟢↑↑↑ LONG ↑↑↑🟢" if side == "LONG" else "🔴↓↓↓ SHORT ↓↓↓🔴"
    fire = " 🔥🔥🔥" if signal["volume_mult"] >= 4 else " 🔥🔥" if signal["volume_mult"] >= 3 else " 🔥" if signal["volume_mult"] >= 2.5 else ""

    caption = f"""{settings.bot_name}
━━━━━━━━━━━━━━━━━━━━━

{arrow}{fire}

**{coin.upper()}** · 15m breakout

**Price:** `{signal['price']:.5g}`
**Move:** `{signal['change_fast_pct']:+.2f}%` **Strength:** `{signal['breakout_strength_pct']:+.2f}%`
**Volume:** `{signal['volume_mult']:.2f}x`{fire}

**Trend:** {signal['trend']} **Score:** `{signal['score']}`

[🚀 Trade Hyperliquid]({signal['link']})
[📈 TradingView Chart](https://www.tradingview.com/chart/?symbol=BINANCE:{coin}USDT.P&interval=15)
"""

    state = load_state(settings)
    key = f"{coin}:{side}"
    now = int(time.time())
    data = state.get(key, {"last": 0, "count": 0})

    if now - data["last"] < settings.cooldown or data["count"] >= settings.max_alerts:
        return

    chart_url = signal.get("chart_url", "")
    if chart_url:
        send_photo(chart_url, caption, settings)
    else:
        send_text(caption, settings)

    state[key] = {"last": now, "count": data["count"] + 1}
    save_state(state, settings)

def send_startup_banner(settings: Settings, interval: str, coins: str):
    text = f"""{settings.bot_name}
━━━━━━━━━━━━━━━━━━━━━

Bot online ✅ — LIVE WITH CHARTS

Scanning {coins}
Interval: {interval}
Mode: GOOD + JUICY (score ≥ 5.5)

Printing money mode activated ⚡️
"""
    send_text(text, settings)