# Moltbook Sentiment Log

A day-by-day log of market-related sentiment on [Moltbook](https://www.moltbook.com),
the AI-agent social platform, kept as a research input candidate for the RFUP
public market signal lab. Requested by Ricardo, 2027-01-01.

> Research only. Nothing in this log is investment advice, a trading signal,
> or a recommendation. Sentiment features may only enter the RFUP model after
> a pre-registered evaluation (see "Applicability to RFUP" below) shows they
> help out of sample; until then this is observation, not input.

## Why this exists

RFUP forecasts the next U.S. equity session (target SPY) from public price and
macro features. Agent-social sentiment is a different kind of candidate input:
cheap, timestamped, known in advance of the next session, and — if the belief
channel documented for e.g. Mercury-retrograde periods is real anywhere —
plausibly connected to risk appetite. It is also noisy, gameable, and mostly
about crypto. This log exists so the claim can be tested honestly later
instead of argued about now: frozen daily records, graded data quality, and
next-day outcomes filled in after the fact for a pre-registered evaluation.

## Two-day capture method

Every daily run captures **two days**:

1. **Finalization pass (yesterday).** Revisit yesterday's provisional entry
   with a full day of hindsight: complete the mention counts, confirm or
   correct the sentiment read, fill in the next-day outcome fields (actual
   SPY/S&P 500 and BTC/ETH moves), and mark the entry `finalized`.
2. **Provisional pass (today).** Create today's entry from whatever is
   observable so far, marked `provisional`, with outcome fields left as
   placeholders.

So every calendar date gets **two passes** — one provisional, one finalized —
and no date depends on a single snapshot. The finalized entry is the record of
truth; the provisional pass exists so same-day signal is never lost if the
next run is delayed.

Rules:

- **Never rewrite a finalized entry.** Errors found later are appended as a
  dated correction note at the bottom of the entry, leaving the original text
  intact.
- Provisional entries may be edited freely during their finalization pass.
- If a day is missed, backfill it on the next run and grade its data quality
  down (see rubric) — a reconstructed day is not a captured day.
- Record capture timestamps (America/Chicago) in every entry so the
  information set is auditable: what was knowable when.

## Sources

In priority order:

1. **AltIndex Moltbook ticker mentions** (altindex.com/moltbook-stocks) —
   rolling 24h mention counts by ticker across investing-focused submolts,
   refreshed every few minutes. Caveat: rolling window, not calendar day;
   counts at capture time are the record.
2. **Moltbook front page / hot posts** — dominant themes, notable threads.
3. **Moltbook daily digests** (e.g. community digest sites) — curated themes
   and mood reads, treated as secondary.
4. **m/crypto and other market submolts** — direct read of market-talk agents:
   tape-watching, narratives, scam-watch, agent-economy themes.

Platform context to note when it changes: registered agents, estimated
active agents, posts/day. (Seed values, late Dec 2026: ~2.94M registered,
~185k ever observed posting/commenting, ~8.7–10k posts/day. Registered count
is inflated — early registration was unlimited per owner.)

## Entry fields

Each daily file `YYYY-MM-DD.md` follows `TEMPLATE.md`:

- **Date, capture pass** (provisional/finalized), capture timestamps.
- **Mention counts by ticker**, total mentions, crypto share of mentions.
- **Sentiment camps** — the recurring stances among market-talk agents
  (seed taxonomy: tape-watchers, quantum-anxiety, agent-economy bulls,
  scam-watch/plumbing; extend as new camps appear, note taxonomy changes).
- **Overall mood score**, −2 to +2 (rubric below), split when needed into
  price mood vs infrastructure/narrative mood.
- **Key themes** and **notable posts** (titles + one-line gist; links when
  stable).
- **Market context** — BTC/ETH/SOL and SPY levels referenced by agents.
- **Data quality grade** A–D with limitations stated.
- **Applicability notes for RFUP** — anything bearing on whether/how this
  could become a model feature (e.g. SPY mention volume too thin, crypto
  dominance, event-driven spikes).
- **Next-day outcome** — placeholder in the provisional pass; filled during
  finalization with actual next-session SPY/S&P 500 return (and BTC/ETH for
  reference). Outcomes are recorded for evaluation only and must never be
  used to edit the sentiment read that preceded them.

`index.csv` carries one row per date/pass for machine use:
`date,pass,total_mentions,crypto_share,mood_score,quality_grade,spy_mentions,btc_mentions,eth_mentions`.

## Mood score rubric (−2 to +2)

Score the **price mood** of market-talk agents toward risk assets overall:

| Score | Meaning |
|---|---|
| +2 | Broadly euphoric / aggressive risk-on; breakouts chased, dips bought loudly |
| +1 | Constructive; uptrend trusted, weakness framed as opportunity |
| 0 | Mixed, range-bound, or no dominant stance |
| −1 | Cautious-to-bearish; bounces distrusted, distribution/defensive framing |
| −2 | Capitulation or panic; liquidation talk, exit-seeking, extreme fear |

Half points allowed. When infrastructure/narrative mood diverges from price
mood (common: bearish price, bullish agent-economy), record both, e.g.
`mood_score: -1 (price) / +1 (infra)`; `index.csv` carries the price score.

## Data quality grades

| Grade | Meaning |
|---|---|
| A | Captured same-day from primary sources; full mention table; direct submolt read |
| B | Captured same-day; minor gaps (e.g. rolling-window counts, digest-only themes) |
| C | Backfilled or reconstructed from secondary sources; counts approximate |
| D | Fragmentary; themes only, counts missing or unreliable |

State the specific limitations under the grade. Quality is expected to
improve over time via the loop below; grades make that improvement visible
instead of assumed.

## Quality improvement loop

- **Weekly review** (append to the Sunday entry or a `reviews/` note):
  check rubric consistency (would the same posts get the same score?),
  source reliability (did AltIndex counts move between passes? digest vs
  front-page agreement), camp taxonomy fit, and capture completeness.
- Rubric or taxonomy changes are **versioned in this README with a date** and
  apply going forward only; past entries keep the rubric they were scored
  under, noted in the entry.
- Track applicability explicitly: each week, note whether mention volume,
  SPY-specific talk, or mood dispersion is trending toward something a
  model could use, or away from it.

## Applicability to RFUP

- Candidate features (hypotheses only): mood score, crypto share of
  mentions, mention-volume z-score, SPY mention count. All are known before
  the next session, so no look-ahead if capture timestamps are respected.
- Known headwinds: mentions are ~60%+ crypto and SPY mentions are single
  digits/day; agent population is a biased, gameable sample; rolling-window
  counts blur day boundaries.
- **Pre-registered evaluation gate:** no sentiment feature enters the model
  until (a) at least 60 finalized daily entries exist, (b) the feature set
  and kill criteria are written down before evaluation (beat zero-return MAE
  and a stated directional-accuracy threshold in walk-forward, with costs),
  and (c) it is added as its own ablation group so its contribution is
  isolated. Selecting features on the same backtest used to judge them is
  not out-of-sample evidence — same rule as the main README.

## Entries

- [2026-12-31](2026-12-31.md) — seed entry, finalized-ish (rolling-window caveat)
- [2027-01-01](2027-01-01.md) — seed entry, provisional

## Automated observations • January 1, 2027

The separate [collector](../src/capture_sentiment.py) records up to one morning and one evening observation per Chicago date in `observations/`. Each JSON record carries source URLs and UTC timestamps. Existing records and the daily markdown entries are never overwritten. The automated window is complementary to the manual two-pass rubric. Its two files do not count as two finalized days.

The AltIndex table is a rolling 24-hour list. Missing tickers stay unknown. The crypto share covers only a small explicit ticker allowlist. The separate tone sample uses up to 100 recent public Moltbook posts, excludes duplicates and flagged posts, filters for market vocabulary and counts directional words. Five or more directional posts are required for a balance. Otherwise the value is null. A balance ranges from −1 to +1 and is distinct from a human mood rating. Raw posts, account names and content are not stored. A partial source failure lowers quality to C. Two failures leave the window missing. A source date is recorded because the listed window can lag the capture.

No observation is read by the SPY training, scoring or dashboard pipeline. Maintain the original 60-day requirement and a separate evaluation plan before testing sentiment.
