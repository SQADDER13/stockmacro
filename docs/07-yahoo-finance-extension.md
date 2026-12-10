# 7. Third source: Yahoo Finance daily prices

## 7.1 Why

EDGAR changes a few times per quarter and FRED mostly monthly. Prices change every trading day and show how the market reacted to the fundamentals and the macro context. The three-source view `company_quarter_market` puts fundamentals, macro and price into one row per company and quarter, and gives the pipeline a source that moves every business day.

## 7.2 Design

| Topic | Decision | Reason |
|---|---|---|
| Access | The Yahoo chart endpoint is called directly with `urllib`, the endpoint the `yfinance` library wraps | Plain HTTPS keeps the Lambda package dependency-free: no pandas, numpy or native wheels, and `aws cloudformation package` ships only `src/` |
| Raw zone | Response stored unchanged in `raw/yahoo/chart/ticker=<T>/ingest_date=<D>/chart.json` | Same audit and replay principle as the other sources |
| Curated zone | `curated/prices/` and `curated/prices_rejects/`, JSON Lines, partition projection | Same pattern as EDGAR |
| Daily load | `range=1mo` (about 21 bars per ticker); the newest load wins in `prices_latest` | Small daily volume, and corrections or missed days are repaired by the overlap |
| History load | Once, `{"range":"5y","ingest_date":"2026-12-09"}`, written to its own partition and labelled `trigger = backfill` | Later daily runs never overwrite the history |
| Complete days only | Bars with `trade_date >= ingest_date` are dropped | The 17:00 UTC schedule fires before the US close, so the day's bar is still in progress. The rule also stops a replay from seeing the future |
| Cleaning | `flatten_yahoo` in `src/transform.py`, pure Python like the EDGAR and FRED cleaning. Rejects with reason: `missing_close`, `non_positive_price`, `high_below_low`, `negative_volume`, `duplicate_day`. Ticker `BRK.B` is requested as `BRK-B` | Same rejects-table approach as EDGAR |
| Failure policy | Up to 10 % of tickers may fail (`MAX_FAIL_RATIO`); more than that fails the run so Lambda retries. If every call fails, the curated partition is left untouched | A few bad symbols never fail the day, and a block is immediately visible |

## 7.3 Cost

30 calls per day, about 1 minute of Lambda at 256 MB (free tier), curated data of about 10 MB for the history plus about 0.1 MB per day. The effect on the monthly estimate is negligible.

## 7.4 Resilience by design

| Event | Built-in response |
|---|---|
| Rate limit or block (HTTP 429/403) | 0.5 s pause between calls, retry with back-off, failure threshold; the EDGAR and FRED functions run independently |
| Change in the JSON structure | Raw responses are stored, so parsing can be updated and replayed |
| Dividend or split adjusts `adj_close` | Both `close` and `adj_close` are stored; `prices_latest` takes the newest load |
| Terms of use | Personal and coursework use, no redistribution (see `06-data-sources-and-genai.md`) |

## 7.5 KPIs for this source (queries in `sql/kpi_prices.sql`)

| KPI | Target | Basis |
|---|---|---|
| Price coverage: tickers with a bar on the latest trading day | 30 of 30 | Watchlist size, same idea as the EDGAR coverage KPI |
| Price freshness: days between the load and its newest bar | At most 1 trading day (3 calendar days after a weekend) | One daily load plus the complete-days-only rule |
| Price correctness: rejected share of rows | Below 1 % | Same threshold as EDGAR |

## 7.6 Tests

`tests/test_prices.py` runs with a fake S3 and fake responses, no network. It covers: incomplete day dropped, rejects with reasons, Yahoo error and empty result raise, raw and curated keys, `BRK.B` mapped to `BRK-B`, idempotent re-run, trigger labels, 1 of 10 failures tolerated, 2 of 10 fails the run, all-fail leaves the partition untouched, rejects keep their reason. The live endpoint was exercised from AWS on 2026-12-09 and 2026-12-10: 30 of 30 tickers in both runs.

## 7.7 Results

Collected on 2026-12-10 with `scripts/collect_evidence.py` (read-only Athena queries in workgroup `stockmacro-wg` plus the run summaries from S3). The unedited output is in [evidence-2026-12-10.md](evidence-2026-12-10.md).

### Runs

| ingest_date | trigger | range | tickers ok | valid rows | rejected | newest bar | lag (days) |
|---|---|---|---|---|---|---|---|
| 2026-12-09 | backfill (history load) | 5y | 30/30 | 37,590 | 0 | 2026-12-08 | 1 |
| 2026-12-10 | manual (daily-style load) | 1mo | 30/30 | 630 | 0 | 2026-12-09 | 1 |

### KPIs

| KPI | Target | Measured |
|---|---|---|
| Price coverage | 30 of 30 tickers | 30 of 30 (latest trading day 2026-12-09) |
| Price freshness | At most 1 trading day | 1 day on both loads |
| Price correctness | Below 1 % rejected | 0.0 % (0 of 37,590 and 0 of 630) |

### Interpretation

- **The endpoint delivers from AWS.** Both runs fetched all 30 tickers on the first attempt.
- **Volumes match the design.** 37,590 rows = 30 tickers x 1,253 daily bars (about 5 years, oldest bar 2021-12-10). 630 rows = 30 tickers x 21 bars. The loads overlap by about a month and `prices_latest` keeps the newest load per ticker and day, so the views contain no duplicates.
- **Freshness follows the design.** The complete-days-only rule drops the load day's bar, so a load on day D ends with the bar of D-1 or earlier; a lag of 1 confirms the rule. After a weekend or holiday the lag is up to 3 calendar days, which the target allows.
- **Correctness 0.0 %:** the rules are proven by unit tests and the live data stayed clean.

### The three-source view `company_quarter_market`

| Check | Result |
|---|---|
| Company-quarters in the view | 813 for 30 tickers |
| With a price (`close_quarter_end` not NULL) | 603 (74.2 %); the price history starts 2021-12-10 |

Apple, last 8 quarters (values rounded):

| period_end | net margin % | fed funds % | 10y yield % | close | price change QoQ % |
|---|---|---|---|---|---|
| 2026-09-26 | NULL | 3.67 | 4.76 | 333.02 | 15.09 |
| 2026-06-27 | 27.23 | 3.63 | 4.42 | 289.36 | 14.02 |
| 2026-03-28 | 26.60 | 3.64 | 4.20 | 253.79 | -6.65 |
| 2025-12-27 | 29.28 | 3.90 | 4.10 | 271.86 | 6.77 |
| 2025-09-27 | NULL | 4.29 | 4.26 | 254.63 | 24.11 |
| 2025-06-28 | 24.92 | 4.33 | 4.36 | 205.17 | -7.64 |
| 2025-03-29 | 25.99 | 4.33 | 4.45 | 222.13 | -11.30 |
| 2024-12-28 | 29.23 | 4.65 | 4.28 | 250.42 | 7.48 |

Quarter-on-quarter change is the percentage change of `close_quarter_end` against the previous row of the same ticker (333.02 / 289.36 - 1 = 15.09 %). Fiscal year-end quarters carry price and macro columns; their flow metrics sit in the annual filing.

Latest quarter, five companies:

| ticker | period_end | revenue | net margin % | fed funds % | 10y yield % | close | trading days |
|---|---|---|---|---|---|---|---|
| AAPL | 2026-09-26 | NULL | NULL | 3.67 | 4.76 | 333.02 | 64 |
| JPM | 2026-09-30 | NULL | NULL | 3.67 | 4.76 | 330.83 | 64 |
| MSFT | 2026-09-30 | 92.3 bn | 39.69 | 3.67 | 4.76 | 512.90 | 64 |
| NVDA | 2026-10-25 | 115.8 bn | 56.36 | 3.88 | 5.05 | 132.82 | 49 |
| XOM | 2026-03-31 | 85.1 bn | 4.91 | 3.64 | 4.20 | 169.66 | 61 |

NVIDIA's quarter is still running (49 trading days): `close_quarter_end` is the latest available close and the macro values are quarter-to-date averages.
