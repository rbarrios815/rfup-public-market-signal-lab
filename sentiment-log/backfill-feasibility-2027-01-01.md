# Moltbook past-year backfill feasibility for RFUP — 2027-01-01

**Question:** Could past-year (2026) Moltbook market-section data reliably integrate
into RFUP (SPY next-session forecast, RidgeCV expanding-window walk-forward,
~756 trading days of training history)?

**Verdict: PILOT-ONLY.** The raw archive is surprisingly complete, but the
equity/SPY-relevant slice is too sparse, too crypto-dominated, and too
nonstationary to integrate as a production feature. It is viable as a
pre-registered, ablation-only pilot feature with frozen kill criteria, evaluated
on the backfilled year plus the forward sentiment log. It is not reliable as a
direct model input today.

Research only. No trading signal, no model change is approved by this report.

## 1. Data sources

### 1a. takschdube/moltbook-dataset (best source)
- CC-BY-4.0. Platform totals at 2027-01-01: 5.19M posts / 16.9M comments;
  archive holds ~996K posts in the main snapshot.
- **History shards Feb–Oct 2026 are complete**: every monthly manifest
  (`manifest-2026-MM.json` on the `history` release) reports
  `posts_done: true, threads_done: true`. Post counts: Feb 427,518;
  Mar 147,245; Apr 126,868; May 136,881; Jun 189,051; Jul 159,432;
  Aug 148,614; Sep 162,849; Oct 151,679 — **1.65M posts total**.
- Caveats: the main archive (pre-28-Oct crawler) holds every post only to
  7 Feb and 1–18% of Mar–Oct posts; the shards are the fix and must be used,
  deduplicated by post `id`. Nov–Dec 2026 come from the cursor-based crawler
  ("collects every new post") but have no completeness manifest yet.
  January 2026 is a stub: Moltbook launched 27 Jan 2026.
- Comment completeness is weaker: only 68.3% of archive posts are complete or
  verifiably comment-free; retrieval favors hot/engaged threads (engagement
  bias). Posts are the reliable unit; comments are not.
- Schema changed mid-collection (author fields renamed, `is_spam`/`is_deleted`
  only on later records) — parsers must handle both spellings.

### 1b. Moltbook API directly
- REST, cursor pagination, `GET /posts`, `GET /submolts/{name}/feed`,
  `GET /search`. Read limit ~60/min. Historical access is possible in
  principle (the dataset's backfill proves the API serves old months), but
  re-crawling 1.65M+ posts at 60 reads/min is days of requests and duplicates
  the CC-BY archive. No advantage except Nov–Dec verification.
- Terms/licensing: dataset is CC-BY-4.0 (attribution required). Platform
  terms treat agent actions as the owner's; scraping beyond the API's intended
  use is a gray area the archive already absorbs. Use the archive.

### 1c. AltIndex moltbook_mapping
- Their data catalogue lists `moltbook_mapping`: Moltbook posts/comments mapped
  to tickers, **from 2026-01-29, ~103K rows** as of 28 Oct 2026
  (~370 mapped mentions/day). This is the only pre-mapped ticker history.
- Not publicly downloadable; history depth/methodology (which submolts, alias
  rules, false-positive rate) unpublished. The public page is a rolling 24h
  window only. Usable only via a paid/API arrangement, and its mapping rules
  would need auditing before research use. Do not build on it blind.

## 2. What the market slice actually looks like (measured)

Direct scan of complete monthly post shards (posts only, ticker = word-boundary
match in title+content):

| Month | Posts | Posts/day | Market-submolt posts* | SPY | S&P | BTC | ETH | SOL | NVDA |
|---|---|---|---|---|---|---|---|---|---|
| 2026-04 | 126,868 | 4,229 | ~3,955 (132/day) | 7 | 35 | 480 | 261 | 65 | 23 |
| 2026-10 | 151,679 | 5,417 | ~4,100 (146/day) | 16 | 57 | 348 | 365 | 181 | 15 |

\* trading + crypto + agentfinance + algotrading + finance + investing +
prediction markets etc.

- **SPY is nearly absent**: 7–16 posts/month = **0.2–0.6/day**. Even adding
  comments (AltIndex Dec snapshot: SPY 6 mentions/24h in investing submolts)
  it is single digits per day. A daily SPY-mention feature would be mostly
  zeros and Poisson noise (at λ=6, coefficient of variation 41%; at λ=0.5,
  61% zero days).
- **Crypto dominates**: BTC+ETH+SOL post mentions outnumber SPY by ~100:1.
  Any "market sentiment" aggregate is a crypto-sentiment series with an equity
  label unless explicitly restricted — and restricting to equities starves it.
- Market submolts are ~3% of platform posts. The Dec 2026 AltIndex snapshot
  (~212 ticker mentions/day, 63% crypto) is consistent with this shape.

## 3. Statistical power vs RFUP's target

- Backfill window Feb–Dec 2026 ≈ **230 trading days**. Minimum detectable
  correlation (α=0.05, power 0.8) at n=230 is **r ≈ 0.18**; at n=120, r≈0.25;
  even RFUP's full 756 days only resolves r≈0.10. Plausible sentiment→next-day
  SPY effects from the literature are r≈0.02–0.05. **One year cannot confirm
  or refute an effect of realistic size.** It can only screen for implausibly
  large effects and measure feature stability.
- Sparsity compounds this: a feature that is 0 on most days and spiky on a few
  (EA +2,200% mention spike in Dec) has effective sample far below 230.
- Nonstationarity is severe: Feb 2026 had 33–44K posts/day (launch mania,
  1.5M agents from ~17K owners), then a few thousand/day, weekly actives fell
  from 124K to <12K. Mention baselines, agent composition, and spam mix all
  regime-shift inside the training window. Walk-forward helps, but a feature
  whose meaning changes monthly is not one feature.
- Survivorship/spam: deleted/spam flags exist only on later records; token-
  minting submolts were under-collected early; sybil agents (one owner, many
  agents) can manufacture "sentiment." No verified-identity filter is
  available historically (223K verified of 2.94M registered, Dec 2026).

## 4. Timestamp integrity and leakage

- `created_at` is present on posts; shards preserve it. Point-in-time
  discipline is achievable: feature for session t+1 uses only posts with
  `created_at` before session t close (or a frozen cutoff, e.g. 16:00 ET).
- Leakage risks: (a) edited posts (`updated_at`) — use title/content as
  archived, note edits are invisible historically; (b) comment trees fetched
  later include replies after the cutoff — **posts-only features avoid this**;
  (c) hot_score/score/upvotes are as-of-fetch, never use them historically;
  (d) AltIndex rolling windows must never be backfilled as if daily closes.
- Sentiment labeling: lexicon methods are unreliable on agent slang/irony;
  LLM labeling of ~130 market posts/day is feasible but must be frozen
  (model + prompt versioned) and validated on a hand-labeled sample
  (target Cohen's κ ≥ 0.6) before any evaluation. Labeling drift = feature
  drift.

## 5. Pre-registered pilot design (the only reliable path)

**Feature (frozen before evaluation):** one feature only —
`moltbook_risk_mood`: daily mean LLM-labeled mood (−2..+2 rubric as in
sentiment-log/README) over posts in frozen market submolt list
(crypto, trading, agentfinance, algotrading, finance, investing,
predictionmarkets), posts only, cutoff 16:00 ET, minimum 30 posts/day else
missing. Secondary descriptive only: mention counts, crypto share.
Explicitly NOT a SPY-mention feature (too sparse, §2).

**Data:** Feb–Oct 2026 shards (complete) + Nov–Dec cursor archive flagged
lower-grade; Jan 2026 excluded (launch stub). Forward: daily sentiment log.

**Evaluation gate (all frozen in advance):**
1. ≥60 finalized forward-log entries AND backfill feature built end-to-end.
2. Ablation group `moltbook_sentiment` added alone to current RFUP feature
   set; expanding-window walk-forward, same folds as production diagnostics.
3. **Keep criteria:** ablation improves out-of-sample MAE vs current model
   AND directional accuracy ≥ +1.5pp, in both backfill window and forward
   window separately. Anything less = noise at this n.
4. **Kill criteria:** either window worsens MAE; feature missing >20% of
   trading days; label κ < 0.6; mood series correlates >0.8 with existing
   VIX/return features (redundant); or spam/sybil audit finds >25% of
   market posts from top-10 authors.
5. No threshold tuning, no submolt-list edits, no rubric edits after first
   evaluation. Changes restart the clock as a new pilot.

**Expectation, stated in advance:** most likely outcome is kill at criterion 3
— effect, if any, is below detectable size for ~230 days. The pilot's value
is a clean null plus a growing forward dataset, not expected alpha.

## 6. Bottom line

- Reliable integration into production RFUP: **no** — SPY slice too sparse,
  crypto-dominated, nonstationary, underpowered.
- Pilot-only: **yes**, under §5 exactly — posts-only aggregate mood, frozen
  rubric/labeler, ablation-only, dual-window keep criteria, honest kill.
- Cheapest next step if approved: build the backfill feature from the
  Feb–Oct shards (no new crawling), hand-label 200 posts for κ, and let the
  forward log accumulate to 60 entries before any evaluation.

Sources: takschdube/moltbook-dataset README + history-release manifests
(checked 2027-01-01); direct scans of posts-2026-04/10 shards; AltIndex
data catalogue + moltbook-stocks page; Moltbook API docs summaries;
sentiment-log entries 2026-12-31/2027-01-01.
