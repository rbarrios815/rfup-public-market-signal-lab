# RFUP v1 evaluation plan • 2027-01-01

Registered before running the new SPY experiment. A changed rule needs its own version and fresh prospective period. Keep this document and the original outcomes intact. This is research software.

## What counts

* Target the next regular XNYS session's SPY close relative to the origin close. Use unadjusted USD ETF OHLCV, no dividends, no proxy, no filled gaps. Use 756 consecutive training origins per fit after 200 bars of warm-up. The latest training target ends at the forecast origin. Retrain on each origin.
* The historical diagnostic is 504 consecutive targets ending 2026-12-31. We have already seen earlier index results over overlapping dates. Treat these prices as today's history, with no claim that the archive captures original vintages. Later historical panels may roll forward and must show their dates.
* The decisive test uses the first 252 consecutive XNYS targets starting with the first v1 SPY lock on the default branch. Use only the first forecast committed before each opening, after the prior regular close. Require at least 240 settled dates, report misses, reject post-open additions and keep unresolved outcomes pending. Archive subsequent forecasts separately by date. Never substitute a reconstruction or a branch test for a live forecast.
* Freeze the original provider, forecast, origin price, comparison values, creation time, session and model version per target. Do not mix providers to settle a forecast. Use a separate outcome record after the close. If price history changes at the origin, flag the discrepancy and leave that result unresolved. A change in model specification restarts the experiment under another version.

## Frozen model and criteria

Use a standardized linear ridge regression (penalty 100, unpenalized intercept). Inputs are log returns over 1, 5 and 20 sessions, 20-day realized volatility, normalized velocity, acceleration and jerk, relative distances to 20/50/200 moving averages and 20/60 highs and lows, and 20-day volume z-score. Omit exact sign duplicates. Use no macro or sentiment inputs in v1. Evaluate tasks on the same dates.

1. **Return and direction.** Forecast close-to-close log return. Require lower mean absolute error (MAE) than zero, sign accuracy at least 53% and strictly above always up. A flat actual is a distinct sign. For risk comparisons also predict the probability of a positive day.
2. **Volatility.** Predict absolute next log return, floored at zero. This is a daily magnitude proxy. Require lower MAE than the trailing 20-session mean absolute move.
3. **Downturn.** Predict the probability of a close-to-close loss of at least 1% (simple return). Compare mean squared probability error (Brier score) against the prior training frequency, requiring at least 20 events to judge. Clip linear probabilities to [0, 1]. Compare upside probability against its own training frequency. Compare relative reductions in loss versus each task's own baseline. Require positive improvement for each claim.
4. **Independent information.** Remove one input or family at a time, retrain and report the change in loss on identical dates. Positive removal cost suggests added information. Report paired 95% intervals using 2,000 circular moving-block bootstrap resamples of 10 sessions with seed 815. Treat ranks and individual intervals as exploratory given multiple testing. No automatic promotion.
5. **Economic diagnostic.** The signal holds SPY from the next regular open through the close only if predicted return is positive. Charge two basis points on each side. Use the same execution and costs for a daily always-long comparator, and show buy-and-hold and 50% index / 50% zero-yield cash as context. Compound from initial capital one. Never credit a trade at a close already observed. A trading advantage requires higher net compounded return than both daily always-long and buy-and-hold. This test is separate from forecast accuracy.

For an affirmative predictive claim require the full prospective window, coverage above, the task-specific hurdles and a paired 95% interval wholly above zero for the mean loss improvement. Compare direction with always up by paired hit-rate difference as well. Historical threshold passes alone are descriptive.

## Independent sentiment observation

Preserve the existing daily Moltbook log. Timestamp separate read-only snapshots, retain the stated source window, capture quality and missingness, and never revise a score in light of an outcome. No trading, posting, backdating, model input or tuning from these observations. The original minimum of 60 finalized daily entries and a new versioned, pre-specified test with its own ablation still apply. Multiple captures of one date are not multiple observations.
