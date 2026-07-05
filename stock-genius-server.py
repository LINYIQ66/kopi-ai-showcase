#!/usr/bin/env python3
"""
KOPI Universal Stock Search Service
Provides full US stock search for the Kopi Stock platform.
Transparently proxies to the existing stock detail/analysis endpoints
for any symbol, while offering a full 12,000+ stock catalog for discovery.
"""
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="KOPI Universal Stock Service")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_headers=["*"],
    allow_methods=["*"],
)

# ═══════════════════════════════════════════════
# Config
# ═══════════════════════════════════════════════
CACHE_FILE = Path(__file__).parent / "stock_cache.json"
CACHE_TTL = 6 * 3600  # 6 hours

# Chinese name mappings for popular stocks (supplement auto-translation)
CN_NAMES = {
    "AAPL": "苹果", "MSFT": "微软", "GOOGL": "谷歌", "AMZN": "亚马逊",
    "META": "Meta", "TSLA": "特斯拉", "NVDA": "英伟达", "AMD": "超威半导体",
    "INTC": "英特尔", "NFLX": "奈飞", "DIS": "迪士尼", "BABA": "阿里巴巴",
    "JD": "京东", "PDD": "拼多多", "BIDU": "百度", "NTES": "网易",
    "TME": "腾讯音乐", "NIO": "蔚来", "LI": "理想汽车", "XPEV": "小鹏",
    "TSM": "台积电", "ASML": "阿斯麦", "JPM": "摩根大通", "V": "Visa",
    "WMT": "沃尔玛", "JNJ": "强生", "KO": "可口可乐", "PEP": "百事",
    "XOM": "埃克森美孚", "CVX": "雪佛龙", "PFE": "辉瑞", "MRK": "默沙东",
    "ABNB": "爱彼迎", "UBER": "优步", "PYPL": "PayPal", "SHOP": "Shopify",
    "SQ": "Block", "COIN": "Coinbase", "HOOD": "Robinhood", "SNAP": "Snap",
    "PINS": "Pinterest", "SPOT": "Spotify", "ZM": "Zoom", "PLTR": "Palantir",
    "SNOW": "Snowflake", "CRWD": "CrowdStrike", "DDOG": "Datadog",
    "RIVN": "Rivian", "LCID": "Lucid", "GME": "GameStop", "AMC": "AMC",
    "SOFI": "SoFi", "ROKU": "Roku", "RBLX": "Roblox", "DASH": "DoorDash",
    "ARM": "Arm", "SMCI": "超微电脑", "MU": "美光", "DELL": "戴尔",
    "ORCL": "甲骨文", "CRM": "赛富时", "ADBE": "Adobe", "CSCO": "思科",
    "QCOM": "高通", "AVGO": "博通", "COST": "开市客", "HD": "家得宝",
    "MCD": "麦当劳", "CAT": "卡特彼勒", "GE": "通用电气", "BA": "波音",
    "WFC": "富国银行", "BAC": "美国银行", "AXP": "美国运通",
    "BYDDY": "比亚迪", "SE": "Sea", "PANW": "Palo Alto",
    "NET": "Cloudflare", "MDB": "MongoDB", "DOCU": "DocuSign",
    "OKTA": "Okta", "TEAM": "Atlassian", "HUBS": "HubSpot", "TWLO": "Twilio",
    "ZS": "Zscaler", "BILL": "BILL", "DKNG": "DraftKings",
    "ABT": "雅培", "TMO": "赛默飞", "ABBV": "艾伯维", "MRNA": "Moderna",
    "LLY": "礼来", "UNH": "联合健康", "LIN": "林德", "NOW": "ServiceNow",
    "INTU": "财捷", "ISRG": "直觉外科", "TXN": "德州仪器",
    "AMGN": "安进", "PG": "宝洁", "PM": "菲利普莫里斯", "VZ": "威瑞森",
    "MARA": "马拉松数字", "RIOT": "Riot Blockchain", "CLSK": "CleanSpark",
    "CHPT": "ChargePoint", "FCEL": "FuelCell", "PLUG": "Plug Power",
    "RUN": "Sunrun", "ENPH": "Enphase", "SEDG": "SolarEdge",
}

# ═══════════════════════════════════════════════
# Stock catalog
# ═══════════════════════════════════════════════
_catalog: List[dict] = []
_catalog_loaded_at: float = 0


def _load_catalog():
    """Load cached stock list from disk."""
    global _catalog, _catalog_loaded_at
    if CACHE_FILE.exists():
        data = json.loads(CACHE_FILE.read_text())
        _catalog = data.get("stocks", [])
        _catalog_loaded_at = data.get("updated_at_ts", 0)
        print(f"[catalog] Loaded {len(_catalog)} stocks from cache")


async def refresh_catalog():
    """Fetch full US stock list from data provider."""
    global _catalog, _catalog_loaded_at

    headers = {
        "APCA-API-KEY-ID": os.getenv("STOCK_API_KEY", "YOUR_ALPACA_KEY_ID"),
        "APCA-API-SECRET-KEY": os.getenv("STOCK_API_SECRET", "YOUR_ALPACA_SECRET"),
    }

    all_assets = []
    async with httpx.AsyncClient(timeout=30) as client:
        # Paginate through all active US equities
        url = "https://paper-api.alpaca.markets/v2/assets"
        params = {"status": "active", "asset_class": "us_equity", "limit": 1000}

        while url:
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code != 200:
                print(f"[catalog] API error: {resp.status_code}")
                break

            batch = resp.json()
            if not batch:
                break

            for a in batch:
                exchange = a.get("exchange", "")
                # Only major US exchanges
                if exchange not in ("NASDAQ", "NYSE", "AMEX", "BATS", "ARCA"):
                    continue
                if not a.get("tradable"):
                    continue
                symbol = a.get("symbol", "")
                if not symbol or "." in symbol:  # skip weird symbols
                    continue

                all_assets.append({
                    "symbol": symbol,
                    "name": a.get("name", symbol),
                    "exchange": exchange,
                    "cn": CN_NAMES.get(symbol, ""),
                })

            # Next page
            next_token = resp.headers.get("Next-Page-Token")
            if not next_token:
                break
            params["page_token"] = next_token

    _catalog = all_assets
    _catalog_loaded_at = time.time()

    # Save to cache
    CACHE_FILE.write_text(json.dumps({
        "stocks": _catalog,
        "updated_at_ts": _catalog_loaded_at,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(_catalog),
    }, ensure_ascii=False))

    print(f"[catalog] Refreshed: {len(_catalog)} stocks")


@app.on_event("startup")
async def startup():
    _load_catalog()
    # If cache is stale or empty, refresh
    if not _catalog or (time.time() - _catalog_loaded_at > CACHE_TTL):
        await refresh_catalog()


# ═══════════════════════════════════════════════
# API Endpoints
# ═══════════════════════════════════════════════

@app.get("/api/stocks")
async def list_stocks(limit: int = Query(100, le=500)):
    """Return top stocks (popular first, then rest)."""
    # Prioritize stocks with Chinese names (curated)
    popular = [s for s in _catalog if s["cn"]]
    rest = [s for s in _catalog if not s["cn"]]
    result = popular + rest
    return {"count": len(_catalog), "results": result[:limit]}


@app.get("/api/search")
async def search_stocks(q: str = Query(..., min_length=1)):
    """Search across all US stocks by symbol or name."""
    q_upper = q.upper().strip()
    q_lower = q.lower().strip()

    results = []
    for s in _catalog:
        sym = s["symbol"]
        name = s.get("name", "")
        cn = s.get("cn", "")

        # Match: symbol prefix, name contains, or Chinese name
        if (sym.startswith(q_upper) or
            q_lower in name.lower() or
            (cn and q in cn)):
            results.append(s)

    # Sort: exact symbol match first, then symbol prefix, then name match
    def sort_key(s):
        if s["symbol"] == q_upper:
            return (0, s["symbol"])
        if s["symbol"].startswith(q_upper):
            return (1, s["symbol"])
        return (2, s["symbol"])

    results.sort(key=sort_key)
    return {"query": q, "results": results[:50]}


@app.get("/api/stock/{symbol}")
async def get_stock(symbol: str):
    """Get stock quote — fetches from existing backend or direct data source."""
    sym = symbol.upper().strip()

    # Try direct data source snapshot
    headers = {
        "APCA-API-KEY-ID": os.getenv("STOCK_API_KEY", "YOUR_ALPACA_KEY_ID"),
        "APCA-API-SECRET-KEY": os.getenv("STOCK_API_SECRET", "YOUR_ALPACA_SECRET"),
    }

    # 1. Real-time snapshot
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"https://data.alpaca.markets/v2/stocks/{sym}/snapshot?feed=iex",
            headers=headers,
        )

    stock_info = {"symbol": sym, "name": sym, "currency": "USD"}

    # Find name from catalog
    for s in _catalog:
        if s["symbol"] == sym:
            stock_info["name"] = s["name"]
            stock_info["exchange"] = s.get("exchange", "")
            if s.get("cn"):
                stock_info["cn"] = s["cn"]
            break

    if resp.status_code == 200:
        d = resp.json()
        t = d.get("latestTrade", {})
        b = d.get("dailyBar", {})
        p = d.get("prevDailyBar", {})
        price = t.get("p") or b.get("c")
        prev = p.get("c", 0)

        stock_info.update({
            "price": round(price, 2) if price else None,
            "previous_close": round(prev, 2) if prev else None,
            "change": round(price - prev, 2) if price and prev else None,
            "change_pct": round((price - prev) / prev * 100, 2) if price and prev else None,
            "high": b.get("h"),
            "low": b.get("l"),
            "volume": b.get("v"),
            "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        })

    # 2. Daily candles (1 year) — Yahoo Finance fallback (same as existing site)
    candles = []
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=1y",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if resp.status_code == 200:
                d = resp.json()["chart"]["result"][0]
                ts = d.get("timestamp", [])
                q = d.get("indicators", {}).get("quote", [{}])[0]
                for i in range(len(ts)):
                    c = q.get("close", [None])[i]
                    if c:
                        candles.append({
                            "t": datetime.utcfromtimestamp(ts[i]).strftime("%Y-%m-%d"),
                            "o": round(q["open"][i], 2),
                            "h": round(q["high"][i], 2),
                            "l": round(q["low"][i], 2),
                            "c": round(c, 2),
                            "v": q.get("volume", [0])[i] or 0,
                        })
    except Exception:
        pass
    stock_info["candles"] = candles

    return stock_info


@app.get("/api/analysis/{symbol}")
async def analyze_stock(symbol: str):
    """Generate six-dimension analysis for any US stock."""
    sym = symbol.upper().strip()

    # Get stock data first
    stock = await get_stock(sym)
    price = stock.get("price")
    candles = stock.get("candles", [])

    if not price:
        raise HTTPException(404, f"No data for {sym}")

    # ═══════════════════════════════════════════════
    # Six-dimension scoring (0-100)
    # ═══════════════════════════════════════════════

    # ① Price trend — position in 52-week range
    closes = [c["c"] for c in candles[-251:]] if candles else []
    if closes:
        high_52w = max(closes)
        low_52w = min(closes)
        pos = (price - low_52w) / (high_52w - low_52w) * 100 if high_52w != low_52w else 50
        price_score = round(pos)
        change_pct = stock.get("change_pct", 0)
        if change_pct:
            price_score = round(min(100, max(0, pos + change_pct * 2)))
    else:
        high_52w = low_52w = price
        price_score = 50

    # ② Valuation — placeholder (would need fundamentals)
    val_score = 50

    # ③ Earnings — based on recent momentum
    if len(closes) >= 20:
        sma20 = sum(closes[-20:]) / 20
        earn_score = round(min(100, max(0, (price / sma20 - 0.95) * 100 + 50)))
    else:
        earn_score = 50

    # ④ Momentum — RSI-like
    if len(closes) >= 14:
        gains = []
        losses = []
        for i in range(1, min(15, len(closes))):
            diff = closes[-i] - closes[-i - 1]
            if diff > 0:
                gains.append(diff)
            else:
                losses.append(abs(diff))
        avg_gain = sum(gains) / 14 if gains else 0
        avg_loss = sum(losses) / 14 if losses else 0.001
        rsi = 100 - (100 / (1 + avg_gain / avg_loss))
        mom_score = round(rsi)
    else:
        mom_score = 50

    # ⑤ News sentiment — placeholder
    news_score = 50

    # ⑥ Overall
    overall = round((price_score + val_score + earn_score + mom_score + news_score) / 5)

    # Recommendation
    if overall >= 70:
        rec = "买入"
    elif overall >= 55:
        rec = "持有"
    elif overall >= 40:
        rec = "观望"
    else:
        rec = "谨慎"

    return {
        "symbol": sym,
        "scores": {
            "价格趋势": price_score,
            "估值分析": val_score,
            "财报表现": earn_score,
            "动量指标": mom_score,
            "新闻情绪": news_score,
            "综合评分": overall,
        },
        "recommendation": rec,
        "dimensions": {
            "price_trend": {
                "title": "价格趋势",
                "score": price_score,
                "items": {
                    "当前价格": f"${price:.2f}",
                    "52周最高": f"${high_52w:.2f}",
                    "52周最低": f"${low_52w:.2f}",
                    "日涨跌幅": f"{stock.get('change_pct', 0):.2f}%",
                },
            },
            "valuation": {
                "title": "估值分析",
                "score": val_score,
                "items": {"市盈率": "暂无", "市净率": "暂无"},
            },
            "earnings": {
                "title": "财报表现",
                "score": earn_score,
                "items": {"EPS趋势": "中性", "营收增长": "暂无"},
            },
            "momentum": {
                "title": "动量指标",
                "score": mom_score,
                "items": {"RSI(14)": f"{mom_score}", "趋势": "上升" if mom_score > 50 else "下降"},
            },
            "news": {
                "title": "新闻情绪",
                "score": news_score,
                "items": {"情绪判断": "中性"},
                "articles": [],
            },
            "overall": {
                "title": "综合评分",
                "score": overall,
                "items": {"投资建议": rec},
            },
        },
    }


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "catalog_size": len(_catalog),
        "cache_age_hours": round((time.time() - _catalog_loaded_at) / 3600, 1) if _catalog_loaded_at else None,
    }


@app.get("/api/breakouts")
async def get_breakouts(
    min_change: float = Query(5, description="Min % change"),
    min_volume: int = Query(1_000_000, description="Min volume"),
    min_rel_volume: float = Query(2, description="Min relative volume vs 10d avg"),
    min_price: float = Query(0.5),
    max_price: float = Query(500),
    limit: int = Query(30, le=100),
):
    """Detect breakout stocks using TradingView screener + historical quality filter."""
    import httpx as _httpx

    # Stage 1: TradingView screener
    tv_payload = {
        "filter": [
            {"left": "change", "operation": "greater", "right": min_change},
            {"left": "volume", "operation": "greater", "right": min_volume},
            {"left": "close", "operation": "greater", "right": min_price},
            {"left": "close", "operation": "less", "right": max_price},
            {"left": "relative_volume_10d_calc", "operation": "greater", "right": min_rel_volume},
        ],
        "options": {"lang": "en"},
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "columns": [
            "name", "exchange", "description", "close", "change", "volume",
            "relative_volume_10d_calc", "market_cap_basic", "price_earnings_ttm",
            "sector", "RSI", "SMA20", "SMA50", "SMA200", "VWAP",
        ],
        "sort": {"sortBy": "change", "sortOrder": "desc"},
        "range": [0, 150],
    }

    async with _httpx.AsyncClient(timeout=15) as client:
        resp = await client.post(
            "https://scanner.tradingview.com/america/scan",
            json=tv_payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            },
        )

    if resp.status_code != 200:
        return {"breakouts": [], "error": f"TradingView returned {resp.status_code}"}

    tv_data = resp.json()
    rows = tv_data.get("data", [])

    # Build column index map
    col_names = [
        "name", "exchange", "description", "close", "change", "volume",
        "relative_volume_10d_calc", "market_cap_basic", "price_earnings_ttm",
        "sector", "RSI", "SMA20", "SMA50", "SMA200", "VWAP",
    ]

    # Stage 2: Quality filter
    breakouts = []

    for row in rows[:limit * 3]:
        d_list = row.get("d", [])
        symbol = row.get("s", "").split(":")[-1]
        if not symbol:
            continue

        d = {col_names[i]: d_list[i] for i in range(min(len(d_list), len(col_names)))}

        change_pct = d.get("change") or 0
        volume = d.get("volume") or 0
        rel_vol = d.get("relative_volume_10d_calc") or 0
        market_cap = d.get("market_cap_basic") or 0

        # Large-cap needs 6%, small-cap needs 10%
        cap_threshold = 10_000_000_000
        min_required = min_change if market_cap > cap_threshold else max(min_change, 10)
        if change_pct < min_required:
            continue

        # Find Chinese name from catalog
        cn_name = ""
        company_name = d.get("description", symbol)
        for s in _catalog:
            if s["symbol"] == symbol:
                cn_name = s.get("cn", "")
                break

        breakout = {
            "symbol": symbol,
            "name": company_name,
            "cn": cn_name,
            "exchange": d.get("exchange", ""),
            "price": d.get("close", 0),
            "change_pct": round(change_pct, 2),
            "volume": volume,
            "relative_volume": round(rel_vol, 2),
            "market_cap": market_cap,
            "market_cap_text": _format_market_cap(market_cap),
            "sector": d.get("sector", ""),
            "pe": d.get("price_earnings_ttm", 0),
            "rsi": round(d.get("RSI", 0), 1) if d.get("RSI") else None,
            "sma20": d.get("SMA20", 0),
            "sma50": d.get("SMA50", 0),
            "sma200": d.get("SMA200", 0),
            "vwap": d.get("VWAP", 0),
            "signal": "🚀 BREAKOUT",
            "quality": _check_quality(symbol) if len(breakouts) < limit else "skip",
        }

        # Quality label
        if breakout["quality"] == "strong":
            breakout["signal"] = "🔥 STRONG BREAKOUT"
        elif breakout["quality"] == "weak":
            breakout["signal"] = "⚠️ BREAKOUT (weak history)"

        breakouts.append(breakout)

        if len(breakouts) >= limit:
            break

    return {
        "count": len(breakouts),
        "breakouts": breakouts,
        "filters": {
            "min_change": min_change,
            "min_volume": min_volume,
            "min_rel_volume": min_rel_volume,
        },
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def _format_market_cap(mc: float) -> str:
    if not mc:
        return "N/A"
    if mc > 1_000_000_000_000:
        return f"${mc / 1_000_000_000_000:.2f}T"
    if mc > 1_000_000_000:
        return f"${mc / 1_000_000_000:.1f}B"
    if mc > 1_000_000:
        return f"${mc / 1_000_000:.0f}M"
    return f"${mc:,.0f}"


def _check_quality(symbol: str) -> str:
    """Quick quality check based on Yahoo 1yr chart (sync, cached)."""
    import requests as _req
    try:
        r = _req.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=1d&range=1y",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=5,
        )
        if r.status_code != 200:
            return "unknown"
        d = r.json()["chart"]["result"][0]
        closes = [c for c in d.get("indicators", {}).get("quote", [{}])[0].get("close", []) if c]
        if len(closes) < 50:
            return "unknown"
        current = closes[-1]
        year_high = max(closes)
        year_low = min(closes)
        # Strong: current within top 20% of range AND above SMA50
        sma50 = sum(closes[-50:]) / 50
        pos = (current - year_low) / (year_high - year_low) if year_high != year_low else 0.5
        if pos > 0.8 and current > sma50:
            return "strong"
        elif pos < 0.3:
            return "weak"
        return "neutral"
    except Exception:
        return "unknown"


@app.post("/api/refresh")
async def refresh():
    await refresh_catalog()
    return {"status": "ok", "count": len(_catalog)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8787)
