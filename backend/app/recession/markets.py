"""Prediction-market recession odds from public, unauthenticated APIs (Kalshi, Polymarket).

Each venue defines "recession" its own way (see RESOLVES), so the page shows them separately
and never averages them. Market titles come from the venues and are displayed as data.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import httpx

KALSHI_URL = "https://api.elections.kalshi.com/trade-api/v2/markets"
KALSHI_SERIES = "KXRECSSNBER"
POLYMARKET_URL = "https://gamma-api.polymarket.com/public-search"
POLYMARKET_PREFIX = "us-recession-by-end-of-"

RESOLVES = {
    "Kalshi": "Two consecutive quarters of negative GDP growth (BEA advance estimates)",
    "Polymarket": "Two consecutive quarters of negative real GDP (BEA), or an NBER recession call",
}


@dataclass
class MarketQuote:
    venue: str
    question: str
    resolves: str
    closes: datetime | None
    probability: float
    bid: float | None
    ask: float | None
    volume_24h: float | None
    url: str


class MarketSource(Protocol):
    name: str

    def fetch(self) -> list[MarketQuote]: ...


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v


def _dt(x) -> datetime | None:
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None


class Kalshi:
    name = "Kalshi"

    def __init__(self, timeout: float = 15) -> None:
        self.timeout = timeout

    def fetch(self) -> list[MarketQuote]:
        r = httpx.get(
            KALSHI_URL,
            params={"series_ticker": KALSHI_SERIES, "status": "open"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        out = []
        for m in r.json().get("markets", []):
            bid, ask = _f(m.get("yes_bid_dollars")), _f(m.get("yes_ask_dollars"))
            last = _f(m.get("last_price_dollars"))
            # Midpoint of a real two-sided quote (a 0.00 bid counts); else the last trade.
            quoted = bid is not None and ask is not None and ask > 0 and ask - bid <= 0.25
            prob = (bid + ask) / 2 if quoted else last
            if prob is None:
                continue
            out.append(
                MarketQuote(
                    venue=self.name,
                    question=str(m.get("title", "")),
                    resolves=RESOLVES[self.name],
                    closes=_dt(m.get("close_time")),
                    probability=prob,
                    bid=bid,
                    ask=ask,
                    volume_24h=_f(m.get("volume_24h_fp")),
                    url=f"https://kalshi.com/markets/{KALSHI_SERIES.lower()}",
                )
            )
        return out


class Polymarket:
    name = "Polymarket"

    def __init__(self, timeout: float = 15) -> None:
        self.timeout = timeout

    def fetch(self) -> list[MarketQuote]:
        r = httpx.get(POLYMARKET_URL, params={"q": "US recession by end of"}, timeout=self.timeout)
        r.raise_for_status()
        out = []
        for e in r.json().get("events", []):
            slug = str(e.get("slug", ""))
            markets = e.get("markets") or []
            # Strict: plain "US recession by end of <year>" events only, not compound markets.
            if not slug.startswith(POLYMARKET_PREFIX) or e.get("closed") or len(markets) != 1:
                continue
            m = markets[0]
            try:
                outcomes = json.loads(m.get("outcomes") or "[]")
                prices = json.loads(m.get("outcomePrices") or "[]")
            except (TypeError, ValueError):
                continue
            if outcomes != ["Yes", "No"] or not prices or m.get("closed"):
                continue
            prob = _f(prices[0])
            if prob is None:
                continue
            out.append(
                MarketQuote(
                    venue=self.name,
                    question=str(m.get("question") or e.get("title", "")),
                    resolves=RESOLVES[self.name],
                    closes=_dt(m.get("endDate") or e.get("endDate")),
                    probability=prob,
                    bid=_f(m.get("bestBid")),
                    ask=_f(m.get("bestAsk")),
                    volume_24h=_f(m.get("volume24hr")),
                    url=f"https://polymarket.com/event/{slug}",
                )
            )
        return out
