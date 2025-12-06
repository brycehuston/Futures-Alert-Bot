import os
import time
import logging
from dataclasses import dataclass
from typing import List, Dict, Any, Optional
from datetime import datetime, timezone
import json

import requests
from dotenv import load_dotenv

from futures_alerts import load_alert_settings, send_startup_banner, handle_futures_alert

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
logger = logging.getLogger()

HL_INFO_URL = "https://api.hyperliquid.xyz/info"

def get_all_coins() -> List[str]:
    try:
        resp = requests.post(HL_INFO_URL, json={"type": "meta"}, timeout=15)
        resp.raise_for_status()
        universe = resp.json()["universe"]
        coins = sorted([asset["name"] for asset in universe if asset.get("szDecimals") is not None])
        logger.info(f"Loaded {len(coins)} coins")
        return coins
    except:
        return ["BTC","ETH","SOL","DOGE","WIF","PEPE","POPCAT","AVAX","LINK","ARB","OP"]

@dataclass
class Candle:
    ts: int
    o: float
    h: float
    l: float
    c: float
    v: float

def fetch_candles(coin: str) -> List[Candle]:
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - 40_000_000
    payload = {
        "type": "candleSnapshot",
        "req": {"coin": coin, "interval": "15m", "startTime": start_ms, "endTime": now_ms}
    }
    try:
        r = requests.post(HL_INFO_URL, json=payload, timeout=12)
        if r.status_code != 200:
            return []
        data = r.json()
        raw = data if isinstance(data, list) else data.get("data", [])
        candles = []
        for bar in raw:
            try:
                if isinstance(bar, dict):
                    ts = int(bar["t"])
                    o = float(bar["o"])
                    h = float(bar["h"])
                    l = float(bar["l"])
                    c = float(bar["c"])
                    v = float(bar.get("v", 0))
                else:
                    ts = int(bar[0])
                    o, h, l, c, v = map(float, bar[1:6])
                candles.append(Candle(ts, o, h, l, c, v))
            except:
                continue
        candles.sort(key=lambda x: x.ts)
        return candles[-60:]  # last 60 for chart
    except:
        return []

def build_signal(coin: str, candles: List[Candle]) -> Optional[Dict[str, Any]]:
    if len(candles) < 30:
        return None

    last = candles[-1]
    prev = candles[-2]

    change_fast = (last.c / prev.c - 1) * 100
    change_slow = (last.c / candles[-4].c - 1) * 100

    range_low = min(c.l for c in candles[-7:-1])
    range_high = max(c.h for c in candles[-7:-1])
    if (range_high / range_low - 1) * 100 < 0.8:
        return None

    vol_avg = sum(c.v for c in candles[-20:]) / 20
    vol_mult = last.v / vol_avg if vol_avg > 0 else 0

    trend = "UP TREND" if sum(c.c for c in candles[-7:]) / 7 > sum(c.c for c in candles[-21:]) / 21 * 1.001 else \
            "DOWN TREND" if sum(c.c for c in candles[-7:]) / 7 < sum(c.c for c in candles[-21:]) / 21 * 0.999 else "RANGE"

    long_break = last.c > range_high * 1.002
    short_break = last.c < range_low * 0.998

    score = 3.0

    if long_break:
        strength = min((last.c / range_high - 1) * 100, 4.0)
        score += 1.5 if vol_mult >= 4 else 1.0 if vol_mult >= 2.5 else 0
        score += 1.0 if change_fast >= 0.4 else 0
        score += 1.0 if change_slow >= 0.8 else 0
        score += 1.5 if trend == "UP TREND" else 0
        score += strength * 0.8
        if score >= 5.5:  # GOOD + JUICY
            chart_data = [{"x": c.ts*1000, "o": c.o, "h": c.h, "l": c.l, "c": c.c} for c in candles[-50:]]
            config = {
                "type": "candlestick",
                "data": {"datasets": [{"data": chart_data, "borderColor": "#00ff00" if long_break else "#ff0000"}]},
                "options": {"plugins": {"legend": {"display": False}}, "scales": {"x": {"display": False}, "y": {"display": True}}}
            }
            chart_url = f"https://quickchart.io/chart?c={json.dumps(config)}&width=800&height=400&format=png"
            return {
                "score": round(score, 1),
                "side": "LONG",
                "price": last.c,
                "change_fast_pct": round(change_fast, 2),
                "breakout_strength_pct": round(strength, 2),
                "volume_mult": round(vol_mult, 2),
                "trend": trend,
                "link": f"https://app.hyperliquid.xyz/trade?symbol=" + coin + "-PERP",
                "chart_url": chart_url
            }

    if short_break:
        strength = min((range_low / last.c - 1) * 100, 4.0)
        score += 1.5 if vol_mult >= 4 else 1.0 if vol_mult >= 2.5 else 0
        score += 1.0 if change_fast <= -0.4 else 0
        score += 1.0 if change_slow <= -0.8 else 0
        score += 1.5 if trend == "DOWN TREND" else 0
        score += strength * 0.8
        if score >= 5.5:
            chart_data = [{"x": c.ts*1000, "o": c.o, "h": c.h, "l": c.l, "c": c.c} for c in candles[-50:]]
            config = {
                "type": "candlestick",
                "data": {"datasets": [{"data": chart_data, "borderColor": "#ff0000"}]},
                "options": {"plugins": {"legend": {"display": False}}, "scales": {"x": {"display": False}, "y": {"display": True}}}
            }
            chart_url = f"https://quickchart.io/chart?c={json.dumps(config)}&width=800&height=400&format=png"
            return {
                "score": round(score, 1),
                "side": "SHORT",
                "price": last.c,
                "change_fast_pct": round(change_fast, 2),
                "breakout_strength_pct": round(strength, 2),
                "volume_mult": round(vol_mult, 2),
                "trend": trend,
                "link": f"https://app.hyperliquid.xyz/trade?symbol={coin}-PERP",
                "chart_url": chart_url
            }

    return None

def main():
    settings = load_alert_settings()
    coins = get_all_coins()

    print("\nALPHA ⚡️ HYPERLIQUID BOT — FULL UNIVERSE — WITH CHART IMAGES\n")
    send_startup_banner(settings, "15m", f"{len(coins)} tokens")

    while True:
        print(f"\nSCAN @ {datetime.now(timezone.utc).strftime('%H:%M:%S UTC')} — {len(coins)} coins")
        found = 0
        for coin in coins:
            try:
                candles = fetch_candles(coin)
                if not candles:
                    continue
                signal = build_signal(coin, candles)
                if signal:
                    found += 1
                    handle_futures_alert(coin, signal, settings)
            except:
                continue
        print(f"SCAN DONE — {found} signals")
        time.sleep(180)

if __name__ == "__main__":
    main()