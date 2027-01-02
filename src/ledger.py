"""Prospective scores use only original v1 SPY locks and their separate outcomes."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd

from experiment import economics, predictive_scores
from feeds import calendar, closed_session

PROTOCOL = "rfup-spy-v1"
SAFETY = pd.Timedelta("15min")


def save_once(path, record):
    path.parent.mkdir(exist_ok=True, parents=True)
    encoded = json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n"
    try:
        with path.open("x", encoding="utf8") as f:
            f.write(encoded)
    except FileExistsError:
        pass
    return json.loads(path.read_text(encoding="utf8"))


def digest(record):
    return hashlib.sha256(json.dumps(record, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read_locks(root):
    cal = calendar()
    records = {}
    for path in sorted(root.glob("*.forecast.json")):
        row = json.loads(path.read_text())
        target = pd.Timestamp(row["next_date"])
        origin = cal.previous_session(target)
        at = pd.Timestamp(row["locked_at_utc"])
        if (
            row["protocol"] != PROTOCOL
            or row["target"] != "SPY"
            or path.name != f"{target.date()}.forecast.json"
            or row["origin_date"] != str(origin.date())
            or not cal.session_close(origin) <= at < cal.session_open(target)
            or (root / f"{target.date()}.missed.json").exists()
        ):
            raise ValueError(f"invalid or conflicting forecast {path.name}")
        records[target] = row
    return records


def advance(root: Path, bars, provider, forecast, now, *, publish, run_id="local", revision="local"):
    cal = calendar()
    origin = bars.index[-1]
    target = cal.next_session(origin)
    opens = cal.session_open(target)
    if (
        forecast["origin_date"] != str(origin.date())
        or forecast["next_date"] != str(target.date())
        or origin != closed_session(now)
        or forecast["origin_close"] != bars.close.iloc[-1]
    ):
        raise ValueError("forecast does not match latest completed session")
    locks = read_locks(root)
    window = cal.session_close(origin) <= now < opens - SAFETY
    if publish and window and target not in locks:
        record = {
            **forecast,
            "protocol": PROTOCOL,
            "target": "SPY",
            "source": provider,
            "locked_at_utc": now.isoformat(),
            "opens_at_utc": opens.isoformat(),
            "run_id": run_id,
            "code_revision": revision,
        }
        save_once(root / f"{target.date()}.forecast.json", record)
        locks = read_locks(root)

    settled, pending, conflicts, missed = [], [], [], []
    for date, lock in locks.items():
        if date > origin:
            continue
        path = root / f"{date.date()}.outcome.json"
        start = pd.Timestamp(lock["origin_date"])
        if not path.exists() and publish:
            if (
                lock["source"] != provider
                or start not in bars.index
                or abs(lock["origin_close"] - bars.at[start, "close"]) > 1e-6
            ):
                conflicts.append(str(date.date()))
            else:
                save_once(
                    path,
                    {
                        "target_date": str(date.date()),
                        "forecast_sha256": digest(lock),
                        "source": provider,
                        "observed_at_utc": now.isoformat(),
                        "actual_open": float(bars.at[date, "open"]),
                        "actual_close": float(bars.at[date, "close"]),
                    },
                )
        if not path.exists():
            pending.append(str(date.date()))
            continue
        actual = json.loads(path.read_text())
        if (
            actual["forecast_sha256"] != digest(lock)
            or actual["target_date"] != str(date.date())
            or actual["source"] != lock["source"]
            or pd.Timestamp(actual["observed_at_utc"]) < cal.session_close(date)
        ):
            raise ValueError("outcome does not match locked forecast")
        settled.append(
            {
                **lock,
                "actual_open": actual["actual_open"],
                "actual_close": actual["actual_close"],
                "actual_return": math.log(actual["actual_close"] / lock["origin_close"]),
            }
        )

    dates = cal.sessions_in_range(min(locks), origin) if locks and min(locks) <= origin else []
    for date in dates:
        if date not in locks:
            missed.append(str(date.date()))
            if publish:
                save_once(
                    root / f"{date.date()}.missed.json",
                    {"date": str(date.date()), "marked_at_utc": now.isoformat(), "status": "no lock"},
                )
    sample = {str(d.date()) for d in dates[:252]}
    rows = pd.DataFrame([r for r in settled if r["next_date"] in sample])
    incomplete = sorted(sample.intersection(pending))
    test = {
        "status": "collecting",
        "elapsed": len(sample),
        "required": 252,
        "settled": len(rows),
        "missed": sorted(sample.intersection(missed)),
        "pending": incomplete,
        "conflicts": conflicts,
        "first": str(min(locks).date()) if locks else None,
        "total_locks": len(locks),
        "total_settled": len(settled),
        "recent": [
            {k: r[k] for k in ("next_date", "locked_at_utc", "predicted_return", "actual_return")}
            for r in settled[-5:][::-1]
        ],
    }
    if len(rows):
        test["scores"] = scores = predictive_scores(rows)
        if len(rows) >= 2:
            # Omit continuous benchmarks across gaps instead of inventing returns.
            _, _, comparators = economics(rows)
            if test["missed"] or incomplete:
                comparators = comparators[:2]
            test["comparisons"] = comparators
    if len(sample) == 252 and not incomplete:
        if len(rows) < 240:
            test["status"] = "insufficient coverage"
        else:
            test["status"] = "complete"
            test["passed"] = {
                "return_direction": (
                    scores["return_mae"]["lo"] > 0
                    and scores["direction"]["model"] >= 0.53
                    and scores["direction"]["lo"] > 0
                ),
                "magnitude": scores["magnitude_mae"]["lo"] > 0,
                "downturn": scores["down_brier"]["lo"] > 0 if scores["down_events"] >= 20 else None,
                "up_probability": scores["up_brier"]["lo"] > 0,
                "trading": (
                    comparators[0]["net_return"] > max(c["net_return"] for c in comparators[1:3])
                    if len(comparators) > 2
                    else None
                ),
            }
    active = locks.get(target)
    status = "locked" if active else ("preview" if window else "missed")
    return active, status, test


def check_deadlines(root, paths, now):
    """Final pre-push check on new files. Never push a late or backdated forecast."""
    locks = read_locks(root)
    for path in paths:
        if path.endswith(".forecast.json"):
            day = pd.Timestamp(Path(path).name.split(".")[0])
            if now >= calendar().session_open(day) - pd.Timedelta("2min") or now < pd.Timestamp(
                locks[day]["locked_at_utc"]
            ):
                raise ValueError("refusing to publish a late forecast")
