# RFUP Public Market Signal Lab

RFUP asks whether SPY's next daily return, move size and downside risk can be forecast from earlier prices and volume. Historical simulations and forecasts recorded before a session have separate scores.

[Evaluation plan](research/protocol-v1.md) · [First historical results](research/results-2027-01-01.md) · [Dashboard](https://rbarrios815.github.io/rfup-public-market-signal-lab/) · [Independent observations](sentiment-log/README.md)

Research only. No order routing, brokerage access or trading. A forecast is a model output, with no promise of future performance.

## Read the dashboard

* **Locked** means an original dated record exists for the target session. Open the timestamp to see the provider, origin price, baselines, predictions and code revision. The dashboard switches to **Awaiting refresh** when that session opens. **No forecast** means the capture window was missed. Historical proxy results are labeled as an archive.
* **Preview only** is a local or branch test. It cannot enter the live score.
* **Forward test** covers the first 252 sessions starting with the first default-branch v1 lock. It requires at least 240 settlements. An unresolved outcome blocks the final assessment. After that period the original test stays fixed. The recent-settlements table keeps updating.
* **Historical test** retrains daily using 756 prior labeled observations per forecast and displays 504 target dates. Historical rows may be recomputed. The simulated intraday rule uses the next open through the close with two basis points per side. The strategy excludes overnight returns and therefore differs from the close-to-close prediction task. The two continuous comparisons start at the first open. All returns exclude dividends, taxes and cash yield.
* **Which inputs helped?** Select a task to see input and family removal tests on the same dates. Positive benefit means lower error with the input. The intervals are exploratory. Many comparisons are made and correlated variables can obscure one another.

## Data and credentials

The requested instrument is SPY in USD. The pipeline validates OHLCV, instrument metadata where provided, the last completed XNYS session, and consecutive exchange dates. It rejects incomplete, stale or duplicate data. It never substitutes an index for ETF history. A failed run preserves the prior committed file with its original date.

The default path requires no credentials. In auto mode, an existing `ALPHA_VANTAGE_API_KEY` enables a first attempt at [Alpha Vantage daily CSV](https://www.alphavantage.co/documentation/#daily). Full history requires an entitled key. The CSV timestamp is normalized to date. If that feed fails or the secret is absent, RFUP requests [Yahoo Finance SPY](https://finance.yahoo.com/quote/SPY/history/) daily chart quotes. This public endpoint has no availability guarantee. It can rate-limit requests. Check the provider's terms for the intended use and redistribution before publishing. Use the raw close field, never the dividend-adjusted close. The former unauthenticated Stooq download returned HTML during testing.

Only the 15 registered price and volume inputs enter the v1 forecasts. FRED data is optional and isolated from v1.

1. Sign in to [FRED and request an API key](https://fred.stlouisfed.org/docs/api/api_key.html).
2. Open [RFUP repository secrets](https://github.com/rbarrios815/rfup-public-market-signal-lab/settings/secrets/actions). Go to Settings → Secrets and variables → Actions → New repository secret.
3. Name it `FRED_API_KEY` and enter the value only in GitHub's secret field. Save it as a secret, never a variable, file, chat message or issue.
4. At the next authorized main refresh, check `metadata.source_status.macro_challengers` in `docs/data/latest.json`. The API [initial release query](https://fred.stlouisfed.org/docs/api/fred/series_observations.html) uses output type 4. The join requires a release date strictly before the origin day. Values expire after ten calendar days. Incomplete series are excluded. Current revised series are never used to fill gaps. A missing key disables these additional tests.

If previously configured, `GOOGLE_SERVICE_ACCOUNT_JSON` and `GOOGLE_SHEET_ID` retain the optional [workbook](https://docs.google.com/spreadsheets/d/1D2jwkfc5rT-54elnimGGFnrEPcGaDaraJkSbO0gXZmg/edit) sync after the main data push. It replaces the five existing Data, Predictions, Backtest, Signals and Model Runs tabs with the latest historical outputs. Column layouts have changed. The committed forward records remain authoritative. Preview and pull-request runs never sync.

## Local checks

Use Python 3.11 or 3.12 from the repository root.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python src/run_resilient.py
cp docs/index.html docs/app.js docs/styles.css preview/
python -m http.server 8000 --directory preview
```

The model downloads current public data into `preview/data`. Open [the preview](http://localhost:8000) locally. Tables remain usable without the external Chart.js script. The test suite uses fixtures and needs no API credentials.

## Automation and audit

* Main refreshes are scheduled on weekdays at 23:30 and 09:20 UTC. The second run can recover from a delayed feed. Local creation closes 15 minutes before the next regular open. A final pre-push guard rejects new forecasts within two minutes of the open. The first file wins on reruns. Review the Git commit time when auditing a lock.
* A forecast in `docs/data/forward/YYYY-MM-DD.forecast.json` is followed by a separate outcome bearing the forecast digest. An origin price revision or change in provider leaves the outcome pending. Missed dates after the first lock are explicit. Missing observations are never backfilled as predictions. The workflows reject changes or deletions to older records. Repository administrators still control Git history. No external immutable storage is claimed.
* Historical outputs in `docs/data` include predictions, baselines, simulated returns, ablations, the run summary and the dashboard payload. Pull requests validate changes without writing production data. Pages deploys only from successful main runs or approved main updates.
* An independent read-only public-data collector runs at 11:10 and 22:10 UTC every day after deployment. It adds a Chicago morning or evening observation to `sentiment-log/observations`. It does not change the manual log or submit content to Moltbook.
