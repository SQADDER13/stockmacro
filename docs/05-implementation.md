# 5. Implementation

## 5.1 Data flow and code

| Step | File | What it does |
|---|---|---|
| Ingest EDGAR | `src/ingest_edgar.py` | Reads `watchlist.csv`, one `companyfacts` call per company at about 5 requests per second (SEC allows 10), User-Agent with contact e-mail, exponential backoff on 429/5xx. Stores the response **unchanged** at `raw/edgar/companyfacts/cik=.../ingest_date=YYYY-MM-DD/`. The run fails only if more than 20 % of companies fail |
| Ingest FRED | `src/ingest_fred.py` | 7 series, API key from Secrets Manager (never logged), raw JSON to `raw/fred/series_id=.../ingest_date=.../`. Fails the run if any series fails |
| Ingest Yahoo | `src/ingest_yahoo.py` | 30 tickers, raw chart JSON to `raw/yahoo/chart/ticker=.../ingest_date=.../`, history load plus daily one-month load (see `07-yahoo-finance-extension.md`) |
| Clean + validate | `src/transform.py` | XBRL tag mapping with priority (for example `RevenueFromContract...` over legacy `Revenues`), 10-Q/10-K only, unit check, rules (missing value, period end before start, future period, negative assets or revenue, missing filing reference), de-duplication of restatements (latest filing wins), FRED `.` dropped, price rules. Called by each Lambda right after the raw file is stored |
| Curate | the three `ingest_*.py` handlers | JSON Lines to `curated/fundamentals/`, `fundamentals_rejects/`, `macro/`, `prices/`, `prices_rejects/`, one file per `ingest_date`, so a re-run writes the same key and is **idempotent** |
| Integrate | `sql/views.sql`, `sql/views_prices.sql` | `company_quarter_macro` joins EDGAR and FRED; `company_quarter_market` adds Yahoo prices. Tables live in the Glue Data Catalog, joins are Athena SQL |
| Schedule | `infra/template.yaml` | EventBridge schedule on each function, daily 17:00 UTC |

## 5.2 Why it keeps working day after day

- **Scheduled:** EventBridge triggers all three functions daily; no manual step is part of the design.
- **Idempotent:** a same-day re-run overwrites the same S3 keys (checked in `tests/test_handlers.py`).
- **Append-only snapshots with `*_latest` views:** history is kept; restatements and FRED revisions are handled.
- **Partition projection:** tomorrow's partition is queryable automatically.
- **Failure handling:** retry with backoff inside the functions, a run summary file per day (`logs/runs/`), CloudWatch metrics for the reliability KPI.
- **Tested:** `tests/test_transform.py` covers every cleaning rule, `tests/test_handlers.py` and `tests/test_prices.py` run the Lambdas end to end with a fake S3 and fake APIs. 17 tests pass locally with `python -m pytest tests`.

## 5.3 Cleaning decisions

- A quarter is a duration of 80-100 days. Q4 flows live inside the annual 10-K figure, so the quarterly view carries Q4 balance-sheet data and the three quarterly flow metrics for Q1-Q3.
- `operating_cash_flow` is reported year-to-date in 10-Qs; it is kept in `fundamentals` with `period_days` and left out of the quarterly view.
- Fiscal quarters of 52/53-week companies end a few days into the next month; the view shifts `period_end` by -7 days before mapping to a calendar quarter.
- Macro series are averaged per calendar quarter (`GDPC1` has one value per quarter).

## 5.4 Deployment

See the quick start in the [README](../README.md). Deployed in the AWS Academy Learner Lab, region us-east-1, CloudFormation stack `stockmacro`, lake bucket `stockmacro-lake-076625553389-us-east-1`.

## 5.5 Execution evidence

### Daily runs, 2026-12-03 to 2026-12-10

Eight daily snapshots are in the lake. Every run summary (`logs/runs/<source>/ingest_date=.../summary.json`) records how it was started in the field `trigger`:

| trigger | Meaning |
|---|---|
| `schedule` | Started by the EventBridge rule |
| `manual` | Invoked by hand for today's date |
| `backfill` | Invoked with a past `ingest_date`: a point-in-time **replay** of that day |

A replay is a faithful reconstruction of a past day. For EDGAR, facts filed after the replay date are dropped in the curated zone and the "future period" rule is judged against the replay date. For FRED, the API is called with `realtime_start` = `realtime_end` = the replay date (vintage data), so each series comes back as it was published that day. The raw files stay the unchanged API responses.

| ingest_date | How produced | FRED rows | EDGAR valid rows | Distinct filings | Rejected |
|---|---|---|---|---|---|
| 2026-12-03 | manual, first run | 2,292 (5 series) | 5,367 | 781 | 0 |
| 2026-12-04 | manual at about 08:45 UTC, then rewritten by a scheduled run at 08:50 UTC | 2,292 (5 series) | 5,367 | 781 | 0 |
| 2026-12-05 | backfill (7 series) | 6,257 | 5,367 | 781 | 0 |
| 2026-12-06 | backfill (7 series) | 6,257 | 5,367 | 781 | 0 |
| 2026-12-07 | backfill (7 series) | 6,260 | 5,367 | 781 | 0 |
| 2026-12-08 | backfill (7 series) | 6,263 | 5,367 | 781 | 0 |
| 2026-12-09 | backfill (7 series) | 6,266 | 5,375 | 782 | 0 |
| 2026-12-10 | manual (7 series) | 6,266 | 5,375 | 782 | 0 |

All eight loads completed with 30 of 30 companies and all FRED series (5 of 5 on 12-03 and 12-04, 7 of 7 from 12-05). Prices add two loads: a 5-year history on 2026-12-09 and a daily-style load on 2026-12-10, both 30 of 30 tickers.

Schedule verification (CloudWatch and S3):

| Check | Result |
|---|---|
| EventBridge `TriggeredRules` / `Invocations` at 06:00 UTC on 12-04 | 1 / 1, `FailedInvocations` 0: the rule fires and delivers the call |
| Scheduled run at 08:50 UTC on 12-04 (rule set to that minute, lab session open) | Succeeded: new log stream, `curated/.../ingest_date=2026-12-04/` files rewritten at 08:50:37 and 08:50:58 |
| Manual runs at about 08:45 UTC | 30/30 companies, 5/5 series |
| Final schedule | Daily 17:00 UTC (18:00 local time), the time the lab session is open |

The AWS Academy Learner Lab executes Lambda functions while a lab session is open. The 17:00 UTC slot was chosen to fall inside the working session, and the `trigger` label makes each day's origin visible in the data.

### Interpretation

- **The data changes over time, exactly as these sources should.** FRED grows from 6,257 rows (12-05) to 6,266 (12-10). `DGS10`, `DGS2` and `T10Y2Y` publish a value each weekday, the other four series are monthly or quarterly, so each weekday adds +3: nothing between 12-05 and 12-06 (weekend), then +3 on Monday 12-07, Tuesday 12-08 and Wednesday 12-09. EDGAR holds 781 filings until 12-08 and gains one filing (+8 facts) in the 12-09 snapshot: NVIDIA's 10-Q, accession 0001045810-26-000101, filed 2026-12-09.
- **Correctness:** 0 rejected rows of 5,375 on every day, against a target of below 1 %. The rules are proven by unit tests and the live data stayed clean.
- **Freshness:** the NVIDIA filing of 12-09 first appears in the real run of 12-10, a lag of **1 day**, inside the target of at most 1 calendar day. The KPI query itself reports 0 days on replayed days, because a replay shows a filing on the day it was filed; freshness is therefore read from real runs (`schedule` or `manual`).
- **Reliability:** every executed load succeeded: 8 of 8 EDGAR, 8 of 8 FRED and 2 of 2 Yahoo loads, 30 of 30 companies each time.
- **Coverage:** 26 of 30 companies (86.7 %) have all four quarterly metrics for their latest quarter. A diagnostic query on `company_quarter_macro` lists the other four. Apple (period 2026-09-26), Visa (2026-09-30) and Disney (2026-10-03) are in a fiscal year-end quarter, which a 10-Q reports with total assets only. JPMorgan reports net income, EPS and total assets; its revenue uses bank-specific tags.
- **Macro join:** `company_quarter_macro` returns one row per company and quarter with the macro context of the same calendar quarter. Apple, last 8 quarters:

  | period_end | revenue | net_income | net margin % | fed funds % | 10y yield % |
  |---|---|---|---|---|---|
  | 2026-09-26 | NULL | NULL | NULL | 3.67 | 4.76 |
  | 2026-06-27 | 109.4 bn | 29.8 bn | 27.23 | 3.63 | 4.42 |
  | 2026-03-28 | 111.2 bn | 29.6 bn | 26.60 | 3.64 | 4.20 |
  | 2025-12-27 | 143.8 bn | 42.1 bn | 29.28 | 3.90 | 4.10 |
  | 2025-09-27 | NULL | NULL | NULL | 4.29 | 4.26 |
  | 2025-06-28 | 94.0 bn | 23.4 bn | 24.92 | 4.33 | 4.36 |
  | 2025-03-29 | 95.4 bn | 24.8 bn | 25.99 | 4.33 | 4.45 |
  | 2024-12-28 | 124.3 bn | 36.3 bn | 29.23 | 4.65 | 4.28 |

  Reading: across these 8 quarters Apple's net margin holds in a band of about 25 to 29 % while the fed funds rate falls from about 4.65 % to about 3.6 %. The seasonal pattern is the clearest signal: the December (holiday) quarters have the highest margins (29.2 % and 29.3 %).

### Added series (2026-12-10)

Because only `DGS10` changed daily, two more daily FRED series were added: `DGS2` (2-year Treasury yield) and `T10Y2Y` (10-year minus 2-year spread, a common recession indicator). It needed no code change beyond the default list in the `FRED_SERIES` environment variable and two columns in `macro_quarterly` and `company_quarter_macro`. The series exist in the partitions from 2026-12-05 onwards; `macro_latest` takes the latest snapshot per series and date, so the join is unaffected.
