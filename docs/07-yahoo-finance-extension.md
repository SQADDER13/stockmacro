# 7. Third source: Yahoo Finance daily prices (added 2026-12-10)

## 7.1 Why
EDGAR changes a few times per quarter and FRED mostly monthly (three Treasury series daily). Prices change every trading day and show how the market reacted to the fundamentals and the macro context. The three-source view `company_quarter_market` puts fundamentals, macro and price into one row per company and quarter.

## 7.2 Design (and what differs from the other two sources)
| Topic | Decision | Reason |
|---|---|---|
| Access | The Yahoo chart endpoint is called directly with `urllib`, the same endpoint the `yfinance` library wraps | `yfinance` needs pandas, numpy and native wheels. The deployment (`aws cloudformation package`) ships only `src/`, so the library would need a Lambda layer that I could not test. Plain HTTPS keeps the package dependency-free. A layer is the fallback if the library itself must be used |
| Raw zone | Response stored unchanged in `raw/yahoo/chart/ticker=<T>/ingest_date=<D>/chart.json` | Same audit and replay principle as the other sources |
| Curated zone | `curated/prices/` and `curated/prices_rejects/`, JSON Lines, partition projection | Same pattern as EDGAR |
| Daily load | `range=1mo` (about 21 bars per ticker), the newest load wins in `prices_latest` | Small daily volume, and corrections or missed days are repaired by the overlap |
| History load | Once, `{"range":"5y","ingest_date":"2026-12-09"}`, written to its own partition so later runs never overwrite it. It is labelled `trigger = backfill` | A same-day daily run would otherwise overwrite a history partition with one month |
| Complete days only | Bars with `trade_date >= ingest_date` are dropped | The schedule (17:00 UTC) fires before the US close, so the bar of the day is still in progress. The rule also stops a replay from seeing the future |
| Cleaning | `flatten_yahoo` in `src/transform.py` (pure Python, like the EDGAR and FRED cleaning). Rejects (with reason): `missing_close`, `non_positive_price`, `high_below_low`, `negative_volume`, `duplicate_day`. Ticker `BRK.B` is requested as `BRK-B` | Same rejects-table approach as EDGAR |
| Failure policy | Up to 10 % of tickers may fail (`MAX_FAIL_RATIO`, as in the EDGAR handler) (delisted or renamed symbols). More than that, or all failing, fails the run, so Lambda retries. If every call fails, the curated partition is not overwritten | Unofficial source: a few bad symbols should not fail the day, a block should be visible |

## 7.3 Cost
30 calls per day, about 1 minute of Lambda at 256 MB (free tier), curated data about 10 MB for the history plus about 0.1 MB per day. The effect on the monthly estimate is negligible and has not been recalculated in the Pricing Calculator.

## 7.4 Risks
| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| Yahoo rate limits or blocks AWS addresses (HTTP 429/403) | Medium | Medium | 0.5 s pause, retry with back-off, failure threshold, the other two sources are unaffected (separate Lambda) |
| Endpoint or JSON structure changes without notice (unofficial) | Medium | Medium | Raw responses are stored, so parsing can be repaired and replayed |
| Terms of use: personal use only | Low for a course project | Medium | Not redistributed, listed in docs/06, a licensed provider would be needed in production |
| Adjusted close changes after dividends or splits | High | Low | Both `close` and `adj_close` stored, `prices_latest` takes the newest load. Replayed days are not point-in-time for `adj_close` |

## 7.5 KPIs for this source (queries in `sql/kpi_prices.sql`)
| KPI | Target | Basis |
|---|---|---|
| Price coverage: tickers with a bar on the latest trading day | 30 of 30 | Watchlist size, same idea as the EDGAR coverage KPI |
| Price freshness: days between the load and its newest bar | At most 1 trading day (3 calendar days after a weekend) | One daily load plus the complete-days-only rule |
| Price correctness: rejected share of rows | Below 1 % | Same placeholder target as EDGAR, to be reported as measured |

## 7.6 Tests
`tests/test_prices.py` (7 tests, fake S3 and fake responses, no network): incomplete day dropped, rejects with reasons, Yahoo error and empty result raise, raw and curated keys, `BRK.B` mapped to `BRK-B`, idempotent re-run, trigger labels, 1-of-10 failure tolerated, 2-of-10 fails the run, all-fail leaves the partition untouched, rejects keep their reason. The tests pass locally. Behaviour against the real Yahoo endpoint from AWS is **not yet verified**.

## 7.7 Results
TODO after deployment: paste the run summary of the history load and of the first daily runs, the three KPI queries and the Apple example from `sql/kpi_prices.sql`. Label manual and backfill runs as such. Do not describe the history load as a real daily run.
