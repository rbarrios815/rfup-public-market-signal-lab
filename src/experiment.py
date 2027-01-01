"""The v1 specification is frozen in research/protocol-v1.md."""

from __future__ import annotations

import numpy as np
import pandas as pd

TRAIN, TEST, ALPHA, COST = 756, 504, 100.0, 0.0002
GROUPS = {
    "returns_and_volatility": ["return_1d", "return_5d", "return_20d", "realized_vol_20d"],
    "derivatives": ["velocity", "acceleration", "jerk"],
    "trend_range_and_volume": [
        "ma_distance_20",
        "ma_distance_50",
        "ma_distance_200",
        "distance_to_20d_high",
        "distance_to_20d_low",
        "distance_to_60d_high",
        "distance_to_60d_low",
        "volume_z_20",
    ],
}
FEATURES = [name for group in GROUPS.values() for name in group]
OUTPUTS = ["predicted_return", "predicted_magnitude", "down_probability", "up_probability"]
TASKS = ["return_mae", "magnitude_mae", "down_brier", "up_brier"]


def labels(returns):
    r = np.asarray(returns)
    return np.column_stack([r, abs(r), r <= np.log(0.99) + 1e-12, r > 0])


def fit_predict(x, y, origins):
    """One independent trailing regression per origin, vectorized across dates and targets."""
    ix = origins[:, None] + np.arange(-TRAIN, 0)
    train = x[ix]
    mu = train.mean(axis=1, keepdims=True)
    scale = train.std(axis=1, keepdims=True)
    scale[scale < 1e-12] = 1.0
    train -= mu
    train /= scale
    delta = (x[origins] - mu[:, 0]) / scale[:, 0]
    target = y[ix]
    mean_y = target.mean(axis=1)
    transpose = train.swapaxes(1, 2)
    weights = np.linalg.solve(
        transpose @ train + ALPHA * np.eye(x.shape[1]), transpose @ (target - mean_y[:, None])
    )
    predictions = mean_y + np.einsum("ij,ijk->ik", delta, weights)
    predictions[:, 1] = np.maximum(predictions[:, 1], 0.0)
    predictions[:, 2:] = predictions[:, 2:].clip(0.0, 1.0)
    return predictions, mean_y, delta[-1] * weights[-1, :, 0]


def bootstrap_indices(n):
    rng = np.random.default_rng(815)
    offsets = rng.integers(n, size=(2000, (n + 9) // 10, 1))
    return ((offsets + np.arange(10)) % n).reshape(2000, -1)[:, :n]


def paired(diff, idx):
    diff = np.asarray(diff)
    low, high = np.quantile(diff[idx].mean(axis=1), [0.025, 0.975])
    return {"gain": float(diff.mean()), "lo": float(low), "hi": float(high)}


def losses(actual, pred):
    delta = np.abs(actual - pred)
    delta[:, 2:] **= 2
    return delta


def predictive_scores(rows):
    actual = labels(rows.actual_return)
    pred = rows[OUTPUTS].to_numpy()
    base = np.column_stack(
        [np.zeros(len(rows)), rows.trailing_magnitude, rows.down_frequency, rows.up_frequency]
    )
    model_loss, base_loss = losses(actual, pred), losses(actual, base)
    idx = bootstrap_indices(len(rows))
    scores = {}
    for i, task in enumerate(TASKS):
        avg = float(base_loss[:, i].mean())
        score = paired(base_loss[:, i] - model_loss[:, i], idx)
        score.update(
            model=float(model_loss[:, i].mean()),
            baseline=avg,
            skill=score["gain"] / avg if avg else None,
        )
        scores[task] = score
    hit = (np.sign(actual[:, 0]) == np.sign(pred[:, 0])).astype(float)
    always_up = actual[:, 3]
    scores["direction"] = {
        **paired(hit - always_up, idx),
        "model": float(hit.mean()),
        "baseline": float(always_up.mean()),
    }
    scores["down_events"] = int(actual[:, 2].sum())
    return scores


def strategy_returns(rows, exposure, cost=COST):
    """All strategy orders enter at next open, exit at close and pay both sides."""
    return np.asarray(exposure, float) * (np.log(rows.actual_close / rows.actual_open) - 2 * cost)


def wealth(logret):
    returns = np.asarray(logret)
    values = np.exp(np.cumsum(returns))
    peaks = np.maximum.accumulate(np.maximum(1.0, values))
    return {
        "strategy_cagr": float(np.expm1(returns.mean() * 252)),
        "strategy_max_drawdown": float((values / peaks - 1).min()),
        "net_return": float(values[-1] - 1),
    }


def economics(rows):
    first_buy = np.asarray(rows.actual_return).copy()
    first_buy[0] = np.log(rows.actual_close.iloc[0] / rows.actual_open.iloc[0])
    first_buy[[0, -1]] -= COST if len(rows) > 1 else 2 * COST
    half = np.log1p(0.5 * np.expm1(first_buy))
    # Half the purchase and liquidation charge, plus intermediate rebalance turnover.
    half[1:] -= COST * np.abs(0.5 * np.exp(first_buy[:-1] - half[:-1]) - 0.5)
    daily = strategy_returns(rows, rows.predicted_return > 0)
    long = strategy_returns(rows, np.ones(len(rows)))
    return (
        daily,
        first_buy,
        [
            {"name": name, **wealth(ret)}
            for name, ret in [
                ("RFUP intraday", daily),
                ("Always long intraday", long),
                ("Buy and hold", first_buy),
                ("50% index / cash", half),
            ]
        ],
    )


def evaluate(features, macro=None):
    # Include the final unknown outcome ONLY as a forecast origin.
    sample = features.tail(TEST + TRAIN + 1)
    if len(sample) != TEST + TRAIN + 1 or not np.isfinite(sample[FEATURES]).all().all():
        raise ValueError("missing consecutive features • no origin substitution")
    if not np.isfinite(sample.target_next_return.iloc[:-1]).all() or pd.notna(
        sample.target_next_return.iloc[-1]
    ):
        raise ValueError("incomplete or misaligned labels")
    origins = np.arange(TRAIN, len(sample))
    y = labels(sample.target_next_return)
    x = sample[FEATURES]
    predictions, prior, effects = fit_predict(x.to_numpy(), y, origins)
    out = pd.DataFrame(predictions, columns=OUTPUTS, index=sample.index[origins])
    out["origin_date"] = out.index.strftime("%Y-%m-%d")
    out["origin_close"] = sample.close
    out["down_frequency"], out["up_frequency"] = prior[:, 2], prior[:, 3]
    out["trailing_magnitude"] = sample.return_1d.abs().rolling(20).mean()
    out["predicted_close"] = out.origin_close * np.exp(out.predicted_return)
    out["signal"] = np.where(out.predicted_return > 0, "LONG", "CASH")
    forecast = out.iloc[-1].to_dict()
    hist = out.iloc[:-1].copy()
    hist["actual_return"] = sample.target_next_return
    hist["actual_close"] = sample.close.shift(-1)
    hist["actual_open"] = sample.open.shift(-1)
    for col in ("velocity", "acceleration", "jerk", "opposite_velocity", "return_1d"):
        hist[col] = sample[col]
    hist = hist.rename(columns={"return_1d": "origin_return_1d"})
    hist.index = sample.index[origins[1:]]
    daily, held, comparisons = economics(hist)
    hist["strategy_return"] = daily
    hist["strategy_equity"] = np.exp(np.cumsum(daily))
    hist["benchmark_equity"] = np.exp(np.cumsum(held))
    scores = predictive_scores(hist)
    metrics = {
        **wealth(daily),
        "mae_return": scores["return_mae"]["model"],
        "directional_accuracy": scores["direction"]["model"],
        "benchmark_cagr": wealth(held)["strategy_cagr"],
        "benchmark_max_drawdown": wealth(held)["strategy_max_drawdown"],
        "rmse_return": float(np.sqrt(np.mean((hist.actual_return - hist.predicted_return) ** 2))),
    }
    actual = y[origins[:-1]]
    model_loss = losses(actual, predictions[:-1])
    idx = bootstrap_indices(TEST)
    tests = []

    def compare(name, kind, frame):
        pred, _, _ = fit_predict(frame.to_numpy(), y, origins[:-1])
        # Positive means the tested variable improves the model in both designs.
        change = losses(actual, pred) - model_loss
        if kind == "addition":
            change *= -1
        record = {"name": name, "kind": kind}
        for i, task in enumerate(TASKS):
            record[task] = paired(change[:, i], idx)
        tests.append(record)

    for group, cols in GROUPS.items():
        compare(group, "family", x.drop(columns=cols))
    for col in FEATURES:
        compare(col, "removal", x.drop(columns=[col]))
    if macro is not None and not macro.empty:
        for col in macro:
            compare(col, "addition", x.join(macro[[col]]))
        compare("all lagged macro", "addition", x.join(macro))
    contributions = sorted(
        [{"feature": f, "contribution": float(v)} for f, v in zip(FEATURES, effects)],
        key=lambda r: -abs(r["contribution"]),
    )
    return (
        hist,
        forecast,
        {
            "metrics": metrics,
            "scores": scores,
            "comparisons": comparisons,
            "effects": tests,
            "feature_importance": contributions,
        },
    )
