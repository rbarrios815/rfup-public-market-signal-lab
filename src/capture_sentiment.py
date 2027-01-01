"""Separate observation stream. No model imports, posting, trading or access keys."""

import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from lxml import html

ROOT = Path(__file__).resolve().parents[1] / "sentiment-log" / "observations"
CHICAGO = ZoneInfo("America/Chicago")
ALT = "https://altindex.com/moltbook-stocks"
MOLT = "https://www.moltbook.com/api/v1/posts?sort=new&limit=100"
CRYPTO = {"BTC", "ETH", "SOL", "BNB", "AVAX", "XRP", "DOGE", "USDC", "USDT", "ADA", "AAVE"}
TOPIC = re.compile(r"\b(spy|s&p 500|equities|stocks?|bitcoin|crypto|btc|ethereum|eth|nasdaq)\b", re.I)
BULL = re.compile(r"\b(bullish|rally|rallies|risk.on|breakout|uptrend)\b", re.I)
BEAR = re.compile(r"\b(bearish|crash|sell.off|risk.off|downtrend|capitulation)\b", re.I)


def mentions(content, at):
    doc = html.fromstring(content)
    text = " ".join(doc.text_content().split())
    match = re.search(r"Last refreshed (\w{3} \d{1,2}, \d{4})", text)
    if not match:
        raise ValueError("no source date")
    stamp = datetime.strptime(match.group(1), "%b %d, %Y").date()
    if abs((stamp - at.astimezone(CHICAGO).date()).days) > 1:
        raise ValueError("stale table")
    counts = {}
    for row in doc.xpath("(//table)[1]//tr[td]"):
        symbol = row.xpath("string(td[2]//span[1])").strip()
        count = row.xpath("string(td[3]/text()[1])").strip().replace(",", "")
        if not re.fullmatch(r"[A-Z0-9.-]{1,12}", symbol) or symbol in counts or not count.isdecimal():
            raise ValueError("unrecognized table")
        counts[symbol] = int(count)
    total = sum(counts.values())
    if not total:
        raise ValueError("empty table")
    return {
        "source": ALT,
        "source_date": str(stamp),
        "window": "rolling 24h • listed tickers only",
        "total_listed": total,
        "counts": counts,
        "spy_mentions": counts.get("SPY"),
        "known_crypto_share": round(sum(counts.get(k, 0) for k in CRYPTO) / total, 5),
    }


def mood(payload, at):
    if not payload.get("success") or not payload.get("posts"):
        raise ValueError("missing posts")
    seen, scores, times = set(), Counter(), []
    for post in payload["posts"]:
        created = datetime.fromisoformat(post["created_at"].replace("Z", "+00:00"))
        if (
            post.get("is_deleted")
            or post.get("is_spam")
            or post["id"] in seen
            or not at - timedelta(hours=24) <= created <= at
        ):
            continue
        seen.add(post["id"])
        times.append(created)
        text = (post.get("title") or "") + " " + (post.get("content") or "")
        if TOPIC.search(text):
            net = int(bool(BULL.search(text))) - int(bool(BEAR.search(text)))
            scores[net] += 1
    if not times:
        raise ValueError("no current posts")
    n = sum(scores.values())
    directional = scores[1] + scores[-1]
    return {
        "source": MOLT,
        "sample": len(seen),
        "oldest_utc": min(times).astimezone(timezone.utc).isoformat(),
        "newest_utc": max(times).astimezone(timezone.utc).isoformat(),
        "market_posts": n,
        "positive": scores[1],
        "negative": scores[-1],
        "mixed_or_unclassified": scores[0],
        "lexical_balance": round((scores[1] - scores[-1]) / directional, 4)
        if directional >= 5
        else None,
    }


def capture(root=ROOT):
    snapshot = {"version": "observation-v1", "errors": {}}
    for key, url, parse in [("listed_mentions", ALT, mentions), ("tone_sample", MOLT, mood)]:
        try:
            r = requests.get(
                url, headers={"User-Agent": "RFUP-Public-Market-Signal-Lab/2.0"}, timeout=(6, 20)
            )
            r.raise_for_status()
            now = datetime.now(timezone.utc)
            snapshot[key] = parse(r.content if key == "listed_mentions" else r.json(), now)
            snapshot[key]["fetched_utc"] = now.isoformat()
        except (
            requests.RequestException,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            IndexError,
        ) as exc:
            snapshot["errors"][key] = type(exc).__name__
    if len(snapshot["errors"]) == 2:
        raise RuntimeError("No usable sources. Leave this capture missing.")
    now = datetime.now(timezone.utc)
    local = now.astimezone(CHICAGO)
    snapshot.update(
        captured_utc=now.isoformat(),
        captured_chicago=local.isoformat(),
        grade="C" if snapshot["errors"] else "B",
        model_input=False,
    )
    path = root / (local.strftime("%Y-%m-%d-%p").lower() + ".json")
    root.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            json.dump(snapshot, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
    except FileExistsError:
        print("Window already captured", path.name)
    else:
        print("Saved", path.name, snapshot["grade"])
    if snapshot["errors"]:
        print("::warning::A source was unavailable", file=sys.stderr)


if __name__ == "__main__":
    capture()
