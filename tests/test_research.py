import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

import build_model as model
import capture_sentiment as sentiment
import experiment as exp
import feeds
import ledger

NOW = pd.Timestamp("2027-01-01T08:00Z")
D = pd.Timestamp("2026-12-31")
CFG = model.Config.load()


@pytest.fixture(scope="module")
def bars():
    days = feeds.calendar().sessions_in_range("2020-01-02", D)
    rng = np.random.default_rng(815)
    price = 100 * np.exp(rng.normal(0, 0.01, len(days)).cumsum())
    return (
        pd.DataFrame(
            {
                "open": price * 0.999,
                "close": price,
                "high": price * 1.01,
                "low": price * 0.99,
                "volume": rng.integers(20000, 90000, len(days)),
            },
            index=days,
        )
        .round(2)
        .rename_axis("date")
    )


def test_alpha_csv_timestamp_and_auto_fallback(bars, monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "fixture-only")
    table = bars.reset_index().rename(columns={"date": "timestamp"})
    monkeypatch.setattr(feeds, "request", lambda *a, **k: table.iloc[::-1])
    valid, status = feeds.fetch_price(CFG, NOW)
    assert status["source"] == "alpha_vantage" and valid.close.equals(bars.close)
    monkeypatch.setattr(feeds, "request", lambda *a, **k: table.tail(100) if k.get("csv") else {})
    monkeypatch.setattr(feeds, "chart_bars", lambda obj: table)
    _, status = feeds.fetch_price(CFG, NOW)
    assert status["source"] == "yahoo_chart" and "alpha_vantage" in status["failed_attempts"]


@pytest.mark.parametrize(
    "issue", ["stale", "partial", "duplicate", "bad_high", "nan", "short", "missing", "html"]
)
def test_reject_bad_history(bars, issue):
    frame = bars.copy()
    if issue == "stale":
        frame = frame.iloc[:-1]
    if issue == "partial":
        frame.loc[pd.Timestamp("2027-01-04")] = frame.iloc[-1]
    if issue == "duplicate":
        frame = pd.concat([frame.iloc[:1], frame])
    if issue == "bad_high":
        frame.loc[D, "high"] = 1
    if issue == "nan":
        frame.loc[D, "volume"] = np.nan
    if issue == "short":
        frame = frame.tail(100)
    if issue == "missing":
        frame = frame.drop(frame.index[101])
    if issue == "html":
        frame = pd.DataFrame({"challenge": ["JavaScript"]})
    with pytest.raises(feeds.FeedError):
        feeds.validate_bars(frame.reset_index(), NOW)


def test_wrong_instrument_rejected():
    with pytest.raises(feeds.FeedError):
        feeds.chart_bars({"chart": {"result": [{"meta": {"symbol": "^GSPC"}}]}})


def test_error_redacted_and_no_index(monkeypatch):
    monkeypatch.setenv("ALPHA_VANTAGE_API_KEY", "example-non-secret-marker")

    def fail(*args, **kwargs):
        raise requests.HTTPError("url?apikey=example-non-secret-marker")

    monkeypatch.setattr(requests, "get", fail)
    with pytest.raises(feeds.FeedError) as caught:
        feeds.fetch_price(CFG, NOW)
    assert "example-non-secret-marker" not in str(caught.value)
    assert "No validated SPY" in str(caught.value)


def test_calendar_including_half_day_and_daylight_saving():
    assert feeds.closed_session(pd.Timestamp("2026-11-27T17:59Z")) == pd.Timestamp("2026-11-25")
    assert feeds.closed_session(pd.Timestamp("2026-11-27T18:00Z")) == pd.Timestamp("2026-11-27")
    assert feeds.closed_session(pd.Timestamp("2026-07-06T20:00Z")) == pd.Timestamp("2026-07-06")
    assert feeds.closed_session(NOW) == D


def test_releases_require_real_availability_and_expire():
    dates = pd.to_datetime(["2026-12-01", "2026-12-03", "2026-12-04", "2026-12-18"])
    obs = [{"date": "2026-12-01", "realtime_start": "2026-12-03", "value": "5.5"}]
    v = feeds.align_initial(obs, dates, "vix")
    assert v.isna().tolist() == [True, True, False, True] and v.iloc[2] == 5.5


def test_no_revised_history_when_key_missing(monkeypatch, bars):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    monkeypatch.setattr(feeds, "request", lambda *a, **kw: pytest.fail("unexpected network"))
    assert feeds.macro_challengers(bars.index)[0].empty


def test_rolling_ridge_agrees_with_reference_and_ignores_future():
    rng = np.random.default_rng(41)
    x, y = rng.normal(size=(810, 5)), exp.labels(rng.normal(0, 0.01, 810))
    ix = np.array([760, 791])
    first = exp.fit_predict(x, y, ix)[0]
    scale = StandardScaler().fit(x[4:760])
    ref = Ridge(alpha=100).fit(scale.transform(x[4:760]), y[4:760, 0])
    assert first[0, 0] == pytest.approx(ref.predict(scale.transform(x[760:761]))[0])
    y[760:] = 99.0
    x[761:] = 102.0
    assert np.allclose(first[0], exp.fit_predict(x, y, ix)[0][0])


def test_full_offline_preview(bars, tmp_path):
    out = model.build(bars, {"source": "fixture"}, CFG, tmp_path, clock=lambda: NOW)
    assert out["metadata"]["status"] == "preview" and not (tmp_path / "forward").exists()
    assert out["forecast"]["next_date"] == "2027-01-04"
    assert len(out["series"]) == 504 and out["series"][-1]["date"] == "2026-12-31"
    assert len(out["effects"]) == 18
    assert out["scores"]["direction"]["baseline"] == pytest.approx(
        np.mean([r["actual_return"] > 0 for r in out["series"]])
    )
    assert not any("opposite" in s for s in exp.FEATURES)
    assert json.loads((tmp_path / "latest.json").read_text()) == out


def test_costs_start_from_initial_capital_and_exclude_overnight():
    frame = pd.DataFrame(
        {
            "actual_return": [0.15, 0.20],
            "actual_open": [15.0, 18.0],
            "actual_close": [15.0, 18.0],
            "predicted_return": [0.001, -0.002],
        }
    )
    actual = exp.strategy_returns(frame, frame.predicted_return > 0)
    assert actual.tolist() == pytest.approx([-0.0004, 0])
    assert exp.wealth(actual)["strategy_max_drawdown"] == pytest.approx(np.expm1(-0.0004))
    assert exp.wealth(actual)["net_return"] == pytest.approx(np.expm1(-0.0004))
    assert exp.labels([np.log(0.99), np.log(0.9901)])[:, 2].tolist() == [1, 0]


def forecast(origin=D, price=100.0, predicted=0.005):
    return {
        "origin_date": str(origin.date()),
        "next_date": str(feeds.calendar().next_session(origin).date()),
        "origin_close": price,
        "predicted_return": predicted,
        "predicted_magnitude": 0.01,
        "down_probability": 0.11,
        "up_probability": 0.5,
        "down_frequency": 0.15,
        "up_frequency": 0.51,
        "trailing_magnitude": 0.012,
    }


def table(n):
    ix = feeds.calendar().sessions_in_range(D, "2028-05-31")[:n]
    return pd.DataFrame({"open": 100.0, "close": 100.0}, index=ix)


def lock(root, n=1, pred=0.005, provider="fixture"):
    frame = table(n)
    stamp = feeds.calendar().session_close(frame.index[-1]) + pd.Timedelta(hours=2)
    return ledger.advance(
        root, frame, provider, forecast(frame.index[-1], predicted=pred), stamp, publish=True
    )


def test_repeated_run_preserves_first_prediction_and_outcome(tmp_path):
    a, _, _ = lock(tmp_path)
    b, _, _ = lock(tmp_path, pred=-0.08)
    assert a == b
    path = tmp_path / "2027-01-04.forecast.json"
    data = path.read_bytes()
    _, _, test = lock(tmp_path, 2)
    assert test["settled"] == 1 and test["recent"][0]["predicted_return"] == 0.005
    outcome = tmp_path / "2027-01-04.outcome.json"
    unchanged = outcome.read_bytes()
    lock(tmp_path, 3)
    assert path.read_bytes() == data and outcome.read_bytes() == unchanged
    path.write_text(json.dumps({**a, "predicted_return": -0.9}))
    with pytest.raises(ValueError, match="match locked"):
        lock(tmp_path, 3)


@pytest.mark.parametrize("time", ["2027-01-04T14:15Z", "2027-01-04T14:30Z", "2027-01-04T19:00Z"])
def test_does_not_publish_late(tmp_path, time):
    record, status, _ = ledger.advance(
        tmp_path, table(1), "fixture", forecast(), pd.Timestamp(time), publish=True
    )
    assert record is None and status == "missed" and not list(tmp_path.glob("*.json"))


def test_presend_guard_skipped_days_and_conflict(tmp_path):
    lock(tmp_path)
    with pytest.raises(ValueError):
        ledger.check_deadlines(tmp_path, ["2027-01-04.forecast.json"], pd.Timestamp("2027-01-04T14:31Z"))
    _, _, result = lock(tmp_path, 3, provider="other")
    assert result["pending"] == result["conflicts"] == ["2027-01-04"]
    assert result["missed"] == ["2027-01-05"] and result["settled"] == 0
    assert (tmp_path / "2027-01-05.missed.json").exists()


def test_revised_origin_stays_unresolved(tmp_path):
    lock(tmp_path)
    frame = table(2)
    frame.loc[D, "close"] = 101.0
    _, _, test = ledger.advance(
        tmp_path,
        frame,
        "fixture",
        forecast(frame.index[-1]),
        pd.Timestamp("2027-01-04T22:00Z"),
        publish=True,
    )
    assert test["conflicts"] == ["2027-01-04"] and test["settled"] == 0


def test_first_window_is_fixed_and_low_coverage_cannot_pass(tmp_path):
    lock(tmp_path)
    _, _, result = lock(tmp_path, 260)
    assert result["status"] == "insufficient coverage" and result["elapsed"] == 252
    assert result["settled"] == 1 and len(result["missed"]) == 251


def test_sentiment_missing_is_not_neutral_or_zero():
    date = datetime(2027, 1, 1, 9, tzinfo=UTC)
    doc = b"Last refreshed Jan 1, 2027<table><tr><td></td><td><span>BTC</span></td><td>7<br/>1%</td></tr></table>"
    assert sentiment.mentions(doc, date)["spy_mentions"] is None
    row = {"id": "a", "created_at": "2027-01-01T08:00Z", "title": "bullish bitcoin"}
    result = sentiment.mood({"success": True, "posts": [row, row]}, date)
    assert result["positive"] == 1 and result["lexical_balance"] is None
    with pytest.raises(ValueError):
        sentiment.mentions(b"<html>missing table</html>", date)


def test_observations_cannot_change_the_feature_list():
    assert len(exp.FEATURES) == len(set(exp.FEATURES)) == 15
    for name in ("build_model.py", "experiment.py", "feeds.py", "ledger.py"):
        src = (Path(__file__).parents[1] / "src" / name).read_text()
        assert "sentiment-log" not in src and "import capture_sentiment" not in src


def test_completed_window_scores_only_first_252_and_treats_no_events_as_inconclusive(tmp_path):
    frame = table(254)
    cal = feeds.calendar()
    for day in frame.index[:253]:
        target = cal.next_session(day)
        row = {
            **forecast(day),
            "protocol": ledger.PROTOCOL,
            "target": "SPY",
            "source": "fixture",
            "locked_at_utc": (cal.session_close(day) + pd.Timedelta(hours=1)).isoformat(),
        }
        ledger.save_once(tmp_path / f"{target.date()}.forecast.json", row)
    _, _, result = lock(tmp_path, 254)
    assert result["status"] == "complete" and result["settled"] == 252
    assert result["total_settled"] == 253 and result["passed"]["downturn"] is None
    assert result["passed"]["return_direction"] is False


def test_fred_experiment_never_uses_current_vintages(monkeypatch, bars):
    monkeypatch.setenv("FRED_API_KEY", "fixture")
    monkeypatch.setattr(feeds, "MACRO", {"vix": "VIXCLS"})

    def request(url, params):
        assert params["output_type"] == 4 and params["realtime_start"] == "1776-07-04"
        return {
            "observations": [
                {"date": str(day.date()), "realtime_start": str(day.date()), "value": str(n)}
                for n, day in enumerate(bars.index)
            ]
        }

    monkeypatch.setattr(feeds, "request", request)
    challenger, status = feeds.macro_challengers(bars.index)
    assert challenger.vix.iloc[-1] == len(bars) - 2
    assert "initial releases" in status["vix"]
    assert "vix" not in exp.FEATURES


def test_preview_cannot_publish_from_pr(monkeypatch):
    import sys

    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REF", "refs/pull/4/merge")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setattr(sys, "argv", ["build_model.py", "--publish"])
    with pytest.raises(ValueError, match="restricted"):
        model.run()
