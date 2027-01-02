"""Validated daily SPY bars and optional release-aware macro challengers."""

from __future__ import annotations

import os
from functools import cache
from io import StringIO

import exchange_calendars as xcals
import numpy as np
import pandas as pd
import requests

AGENT = (
    "RFUP-Public-Market-Signal-Lab/2.0 (+https://github.com/rbarrios815/rfup-public-market-signal-lab)"
)
BARS = ["open", "high", "low", "close", "volume"]
MACRO = {
    "vix": "VIXCLS",
    "ust_2y": "DGS2",
    "ust_10y": "DGS10",
    "ust_30y": "DGS30",
    "curve_10y_2y": "T10Y2Y",
    "ig_oas": "BAMLC0A0CM",
    "hy_oas": "BAMLH0A0HYM2",
    "wti": "DCOILWTICO",
    "dollar": "DTWEXBGS",
}
MIN_BARS = 200 + 756 + 504


class FeedError(RuntimeError):
    """A public, credential-free error description."""


@cache
def calendar():
    return xcals.get_calendar("XNYS", start="2000-01-01", end="2040-12-31")


def closed_session(at):
    cal = calendar()
    day = at.tz_convert("America/New_York").tz_localize(None).normalize()
    session = cal.date_to_session(day, direction="previous")
    return session if at >= cal.session_close(session) else cal.previous_session(session)


def request(url, params, *, csv=False):
    # requests exceptions can include the full URL and API key.
    try:
        res = requests.get(url, params=params, headers={"User-Agent": AGENT}, timeout=(6, 20))
        if res.status_code != 200:
            raise FeedError(f"HTTP {res.status_code}")
        if csv:
            if res.text.lstrip().startswith(("{", "[", "<")):
                raise FeedError("expected full CSV, check provider entitlement or rate limit")
            return pd.read_csv(StringIO(res.text))
        return res.json()
    except (requests.RequestException, ValueError) as exc:
        raise FeedError(type(exc).__name__) from None


def chart_bars(payload):
    chart = payload["chart"]
    if chart.get("error") or len(chart.get("result") or []) != 1:
        raise FeedError("invalid chart response")
    result = chart["result"][0]
    meta = result["meta"]
    identity = tuple(
        meta.get(k) for k in ("symbol", "currency", "instrumentType", "exchangeTimezoneName")
    )
    if identity != ("SPY", "USD", "ETF", "America/New_York") or meta.get("dataGranularity") != "1d":
        raise FeedError("unexpected symbol, currency, asset type, timezone or interval")
    market_time = pd.to_datetime(meta["regularMarketTime"], unit="s", utc=True)
    bars = pd.DataFrame(result["indicators"]["quote"][0])
    bars["date"] = (
        pd.to_datetime(result["timestamp"], unit="s", utc=True)
        .tz_convert("America/New_York")
        .tz_localize(None)
        .normalize()
    )
    if bars.empty or market_time < calendar().session_close(bars.date.iloc[-1]):
        raise FeedError("chart does not include a completed closing quote")
    return bars


def validate_bars(frame, at):
    frame = frame.copy()
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    frame = frame.rename(columns={"timestamp": "date"})
    if frame.columns.has_duplicates or not {"date", *BARS}.issubset(frame.columns):
        raise FeedError("invalid OHLCV schema")
    frame["date"] = pd.to_datetime(frame.date, errors="coerce")
    if frame.date.isna().any() or frame.date.dt.tz is not None or frame.date.duplicated().any():
        raise FeedError("invalid or duplicate session dates")
    frame = frame.set_index("date")[BARS].sort_index()
    latest = closed_session(at)
    if frame.empty or frame.index[-1] != latest:
        raise FeedError(f"expected last completed XNYS session {latest.date()}")
    # A gap cannot be dropped or forward-filled to create a consecutive return.
    frame = frame.loc["2016-01-01":].apply(pd.to_numeric, errors="coerce")
    if len(frame) < MIN_BARS:
        raise FeedError("insufficient daily history")
    if not frame.index.equals(calendar().sessions_in_range(frame.index[0], latest)):
        raise FeedError("missing or non-XNYS sessions")
    if not np.isfinite(frame.to_numpy()).all() or (frame <= 0).any().any():
        raise FeedError("missing, nonpositive or nonfinite observations")
    if (
        (frame.high < frame[["open", "close", "low"]].max(axis=1))
        | (frame.low > frame[["open", "close"]].min(axis=1))
    ).any():
        raise FeedError("inconsistent OHLC bounds")
    # Normalize the cent quotes stored as binary floats by the chart endpoint.
    frame[BARS[:4]] = frame[BARS[:4]].round(2)
    return frame


def fetch_price(config, at):
    if config.target_symbol != "SPY" or config.exchange_calendar != "XNYS":
        raise FeedError("protocol v1 requires SPY on XNYS")
    key = os.environ.get("ALPHA_VANTAGE_API_KEY", "").strip()
    providers = ["alpha_vantage", "yahoo_chart"] if key else ["yahoo_chart"]
    if config.price_provider != "auto":
        providers = [config.price_provider]
    errors = {}
    for provider in providers:
        try:
            if provider == "alpha_vantage" and key:
                raw = request(
                    "https://www.alphavantage.co/query",
                    {
                        "function": "TIME_SERIES_DAILY",
                        "symbol": "SPY",
                        "outputsize": "full",
                        "datatype": "csv",
                        "apikey": key,
                    },
                    csv=True,
                )
            elif provider == "yahoo_chart":
                raw = chart_bars(
                    request(
                        "https://query1.finance.yahoo.com/v8/finance/chart/SPY",
                        {"range": "10y", "interval": "1d"},
                    )
                )
            else:
                raise FeedError("unknown provider or missing full-history key")
            bars = validate_bars(raw, at)
            return bars, {
                "source": provider,
                "effective_symbol": "SPY",
                "is_tradeable": True,
                "price_basis": "USD ETF close, excluding dividends",
                "failed_attempts": errors,
                "bars": len(bars),
            }
        except FeedError as exc:
            errors[provider] = str(exc)
        except (KeyError, TypeError, ValueError, IndexError, OverflowError):
            errors[provider] = "invalid data format"
    raise FeedError(f"No validated SPY history. {errors}")


def align_initial(rows, sessions, name):
    """Use only vintages strictly before the session date. Never assume same-day delivery."""
    data = pd.DataFrame(rows)[["date", "realtime_start", "value"]].copy()
    data["released"] = pd.to_datetime(data["realtime_start"], errors="coerce")
    data["observed"] = pd.to_datetime(data["date"], errors="coerce")
    data["value"] = pd.to_numeric(data["value"], errors="coerce")
    data = data.dropna().sort_values(["released", "observed"])
    if data.empty or (data.released < data.observed).any():
        raise FeedError("invalid release timestamps")
    # Ignore late releases for older dates when a newer observation is already known.
    data = data[data.observed == data.observed.cummax()].drop_duplicates("released", keep="last")
    out = pd.merge_asof(
        pd.DataFrame({"session": sessions}),
        data,
        left_on="session",
        right_on="released",
        allow_exact_matches=False,
        tolerance=pd.Timedelta("10D"),
    )
    return pd.Series(out.value.to_numpy(), index=sessions, name=name)


def macro_challengers(sessions):
    key = os.environ.get("FRED_API_KEY", "").strip()
    candidate, status = pd.DataFrame(index=sessions), {}
    if not key:
        return candidate, {"status": "disabled • FRED_API_KEY absent"}
    for name, code in MACRO.items():
        try:
            result = request(
                "https://api.stlouisfed.org/fred/series/observations",
                {
                    "series_id": code,
                    "api_key": key,
                    "file_type": "json",
                    "output_type": 4,
                    "observation_start": str(sessions[0].date()),
                    "realtime_start": "1776-07-04",
                    "realtime_end": str(sessions[-1].date()),
                    "sort_order": "asc",
                },
            )
            series = align_initial(result["observations"], sessions, name)
            if name in ("wti", "dollar"):
                series = np.log(series.where(series > 0)).diff(5)
            if not np.isfinite(series.tail(1261)).all():
                status[name] = "incomplete initial releases"
                continue
            candidate[name] = series
            status[name] = "initial releases • lagged at least one calendar day"
        except (FeedError, KeyError, ValueError, TypeError, IndexError, OverflowError):
            status[name] = "unavailable • excluded"
    return candidate, status
