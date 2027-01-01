from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from experiment import FEATURES, evaluate, wealth
from feeds import MACRO, calendar, fetch_price, macro_challengers
from ledger import PROTOCOL, advance

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
OUTPUT_DIR = ROOT / "docs" / "data"


@dataclass(frozen=True)
class Config:
    target_symbol: str
    minimum_training_days: int
    retrain_frequency_days: int
    transaction_cost_bps: float
    entry_quantile: float
    exit_quantile: float
    google_sheet_id: str
    google_sheet_url: str
    price_provider: str
    stooq_symbol: str
    exchange_calendar: str

    @classmethod
    def load(cls) -> "Config":
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        return cls(
            target_symbol=str(raw.get("target_symbol", "SPY")),
            minimum_training_days=int(raw.get("minimum_training_days", 756)),
            retrain_frequency_days=int(raw.get("retrain_frequency_days", 1)),
            transaction_cost_bps=float(raw.get("transaction_cost_bps", 2.0)),
            entry_quantile=float(raw.get("entry_quantile", 0.65)),
            exit_quantile=float(raw.get("exit_quantile", 0.35)),
            google_sheet_id=str(raw.get("google_sheet_id", "")),
            google_sheet_url=str(raw.get("google_sheet_url", "")),
            price_provider=str(raw.get("price_provider", "auto")),
            stooq_symbol=str(raw.get("stooq_symbol", "spy.us")),
            exchange_calendar=str(raw.get("exchange_calendar", "XNYS")),
        )


def engineer_features(raw: pd.DataFrame) -> pd.DataFrame:
    data = raw.copy()
    for source in MACRO:
        if source not in data:
            data[source] = np.nan
    log_close = np.log(data["close"])
    data["return_1d"] = log_close.diff()
    data["return_5d"] = log_close.diff(5)
    data["return_20d"] = log_close.diff(20)
    data["realized_vol_20d"] = data["return_1d"].rolling(20).std() * math.sqrt(252)

    scale = data["return_1d"].rolling(60).std().replace(0, np.nan)
    data["velocity"] = data["return_1d"] / scale
    data["acceleration"] = data["velocity"].diff()
    data["jerk"] = data["acceleration"].diff()
    data["opposite_velocity"] = -data["velocity"]
    data["opposite_acceleration"] = -data["acceleration"]

    for window in (20, 50, 200):
        data[f"ma_distance_{window}"] = data["close"] / data["close"].rolling(window).mean() - 1
    for window in (20, 60):
        data[f"distance_to_{window}d_high"] = data["close"] / data["high"].rolling(window).max() - 1
        data[f"distance_to_{window}d_low"] = data["close"] / data["low"].rolling(window).min() - 1

    volume_std = data["volume"].rolling(20).std().replace(0, np.nan)
    data["volume_z_20"] = (data["volume"] - data["volume"].rolling(20).mean()) / volume_std
    data["vix_change_1d"] = data["vix"].diff()
    data["ig_oas_change_5d"] = data["ig_oas"].diff(5)
    data["hy_oas_change_5d"] = data["hy_oas"].diff(5)
    data["wti_change_5d"] = np.log(data["wti"]).diff(5)
    data["dollar_change_5d"] = np.log(data["dollar"]).diff(5)
    data["target_next_return"] = log_close.shift(-1) - log_close
    return data.replace([np.inf, -np.inf], np.nan)


def raw_next_index(index: pd.DatetimeIndex, current: pd.Timestamp) -> pd.Timestamp | None:
    location = index.searchsorted(current, side="right")
    return None if location >= len(index) else index[location]


def next_exchange_session(origin_date, calendar_name="XNYS"):
    if calendar_name != "XNYS":
        raise ValueError("expected XNYS")
    return calendar().next_session(pd.Timestamp(origin_date).normalize())


def select_active_features(
    featured: pd.DataFrame,
    candidates: list[str],
    minimum_complete_rows: int,
) -> list[str]:
    available = [
        feature
        for feature in candidates
        if feature in featured.columns and int(featured[feature].notna().sum()) >= minimum_complete_rows
    ]
    required_columns = ["target_next_return", "close"]
    while available:
        complete_rows = int(featured.dropna(subset=available + required_columns).shape[0])
        if complete_rows >= minimum_complete_rows:
            return available
        missing_counts = {feature: int(featured[feature].isna().sum()) for feature in available}
        available.remove(max(missing_counts, key=missing_counts.get))
    raise RuntimeError("No feature set has enough complete observations for walk-forward training.")


def _prediction_metrics(actual: pd.Series, predicted: pd.Series) -> dict[str, float]:
    error = actual - predicted
    return {
        "mae_return": float(np.mean(np.abs(error))),
        "rmse_return": float(np.sqrt(np.mean(error**2))),
        "directional_accuracy": float(np.mean(np.sign(actual) == np.sign(predicted))),
    }


def _position_metrics(actual, position, transaction_cost_bps):
    # This function receives next open-to-close returns, never prior close-to-open gains.
    return wealth(position.astype(float) * (actual - transaction_cost_bps * 2 / 10_000))


def calculate_benchmarks(result: pd.DataFrame, config: Config) -> list[dict[str, Any]]:
    actual = result["actual_return"]
    prior = result["origin_return_1d"]
    intraday = np.log(result.actual_close / result.actual_open) if "actual_open" in result else None
    benchmark_specs = [
        ("zero_return", pd.Series(0.0, index=result.index), pd.Series(0.0, index=result.index)),
        ("one_day_momentum", prior, (prior > 0).astype(float)),
        ("one_day_mean_reversion", -prior, (prior < 0).astype(float)),
        ("buy_and_hold", prior * 0.0, pd.Series(1.0, index=result.index)),
    ]
    rows: list[dict[str, Any]] = []
    for name, predicted, position in benchmark_specs:
        if name == "buy_and_hold":
            record = {"name": name}
            if "benchmark_equity" in result:
                record.update(wealth(np.diff(np.log(np.r_[1.0, result.benchmark_equity]))))
            rows.append(record)
            continue
        rows.append(
            {
                "name": name,
                **_prediction_metrics(actual, predicted),
                **(
                    _position_metrics(intraday, position, config.transaction_cost_bps)
                    if intraday is not None
                    else {}
                ),
            }
        )
    return rows


def sync_google_sheet(config: Config) -> str:
    credentials_raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip() or config.google_sheet_id
    if not credentials_raw or not sheet_id:
        return "skipped: credentials not configured"
    try:
        import gspread
        from google.oauth2.service_account import Credentials

        info = (
            json.loads(credentials_raw)
            if credentials_raw.startswith("{")
            else json.loads(Path(credentials_raw).read_text())
        )
        credentials = Credentials.from_service_account_info(
            info,
            scopes=[
                "https://www.googleapis.com/auth/spreadsheets",
                "https://www.googleapis.com/auth/drive.file",
            ],
        )
        workbook = gspread.authorize(credentials).open_by_key(sheet_id)
        for tab, filename in {
            "Data": "data.csv",
            "Predictions": "predictions.csv",
            "Backtest": "backtest.csv",
            "Signals": "signals.csv",
            "Model Runs": "model_runs.csv",
        }.items():
            frame = pd.read_csv(OUTPUT_DIR / filename).replace({np.nan: ""})
            worksheet = workbook.worksheet(tab)
            worksheet.clear()
            worksheet.update(
                [frame.columns.tolist()] + frame.astype(object).values.tolist(),
                value_input_option="USER_ENTERED",
            )
        return "success"
    except Exception as exc:
        return f"error: {type(exc).__name__}"


def build(bars, source, config, output, *, publish=False, macro=None, macro_status=None, clock=None):
    if (
        config.minimum_training_days != 756
        or config.transaction_cost_bps != 2
        or config.retrain_frequency_days != 1
    ):
        raise ValueError("configuration differs from the v1 protocol")
    features = engineer_features(bars)
    history, proposal, report = evaluate(features, macro)
    proposal["next_date"] = str(next_exchange_session(bars.index[-1]).date())
    now = pd.Timestamp.now(tz="UTC") if clock is None else clock()
    run_id = os.environ.get("GITHUB_RUN_ID", now.strftime("%Y%m%dT%H%M%SZ"))
    locked, state, forward = advance(
        output / "forward",
        bars,
        source["source"],
        proposal,
        now,
        publish=publish,
        run_id=run_id,
        revision=os.environ.get("GITHUB_SHA", "local"),
    )
    metadata = {
        "protocol": PROTOCOL,
        "generated_at_utc": now.isoformat(),
        "run_id": run_id,
        "data_through": str(bars.index[-1].date()),
        "status": state,
        "target": "SPY",
        "requested_target": "SPY",
        "target_name": "SPY ETF",
        "target_is_tradeable": True,
        "using_proxy_target": False,
        "price_source": source["source"],
        "model": "756-session rolling ridge",
        "sheet_url": config.google_sheet_url,
        "active_feature_count": len(FEATURES),
        "active_features": FEATURES,
        "source_status": {"price": source, "macro_challengers": macro_status or {}},
        "revision_bias_flag": False,
        "revision_bias_note": "Only SPY OHLCV enters the registered model.",
        "historical_start": str(history.index[0].date()),
        "historical_end": str(history.index[-1].date()),
        "historical_sessions": len(history),
    }
    benchmarks = calculate_benchmarks(history, config)
    series = history.copy()
    series.insert(0, "date", history.index.strftime("%Y-%m-%d"))
    payload = {
        "metadata": metadata,
        "forecast": locked or (proposal if state == "preview" else None),
        "forward": forward,
        "benchmarks": benchmarks,
        "series": series.to_dict("records"),
        **report,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "latest.json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n")
    # Machine-readable research outputs. Forecasts never read from this rolling history.
    history.to_csv(output / "predictions.csv", index_label="date")
    history[["origin_date", "signal", "strategy_return"]].to_csv(
        output / "signals.csv", index_label="date"
    )
    features.tail(1500)[["close", *FEATURES]].to_csv(output / "data.csv", index_label="date")
    pd.Series(report["metrics"], name="value").to_csv(output / "backtest.csv", index_label="metric")
    pd.DataFrame(benchmarks).to_csv(output / "benchmarks.csv", index=False)
    pd.DataFrame(report["comparisons"]).to_csv(output / "economics.csv", index=False)
    pd.json_normalize(report["effects"]).to_csv(output / "ablation.csv", index=False)
    pd.json_normalize(metadata).to_csv(output / "model_runs.csv", index=False)
    return payload


def run():
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true", help="Only on the main GitHub Actions refresh")
    parser.add_argument("--output", type=Path, default=ROOT / "preview" / "data")
    args = parser.parse_args()
    if args.publish and (
        os.getenv("GITHUB_REF") != "refs/heads/main"
        or os.getenv("GITHUB_ACTIONS") != "true"
        or os.getenv("GITHUB_EVENT_NAME") not in {"schedule", "workflow_dispatch", "push"}
    ):
        raise ValueError("publication is restricted to main branch refresh runs")
    if not args.publish and args.output.resolve().is_relative_to(OUTPUT_DIR.resolve()):
        raise ValueError("use a separate preview directory")
    config = Config.load()
    bars, source = fetch_price(config, pd.Timestamp.now(tz="UTC"))
    macro, status = macro_challengers(bars.index)
    payload = build(
        bars,
        source,
        config,
        OUTPUT_DIR if args.publish else args.output,
        publish=args.publish,
        macro=macro,
        macro_status=status,
    )
    print(
        json.dumps(
            {
                "metadata": payload["metadata"],
                "scores": payload["scores"],
                "comparisons": payload["comparisons"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run())
