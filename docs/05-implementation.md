# 5. Implementation

## 5.1 Data flow and code
| Step | File | What it does |
|---|---|---|
| Ingest EDGAR | `src/ingest_edgar.py` | Reads `watchlist.csv`, one call per company (`companyfacts`), ~5 req/s (SEC limit 10), User-Agent with contact, exponential backoff on 429/5xx, stores response **unchanged** at `raw/edgar/companyfacts/cik=.../ingest_date=YYYY-MM-DD/`. Fails the run only if more than 20 % of companies fail |
| Ingest FRED | `src/ingest_fred.py` | 7 series (5 at the start, `DGS2` and `T10Y2Y` added on 2026-12-10), API key from Secrets Manager (never logged), raw JSON to `raw/fred/series_id=.../ingest_date=.../`; fails the run if any series fails |
| Clean + validate | `src/transform.py` | XBRL tag mapping with priority (e.g. `RevenueFromContract...` over legacy `Revenues`), keep 10-Q/10-K only, unit check, rules (missing value, period end before start, future period, negative assets/revenue, missing filing reference), de-duplicate restatements (latest filing wins), FRED `.` dropped. Called by both Lambdas right after the raw file is stored |
| Curate | `src/ingest_edgar.py`, `src/ingest_fred.py` | Writes JSON Lines to `curated/fundamentals/`, `curated/fundamentals_rejects/`, `curated/macro/`, one file per `ingest_date` => same key on re-run = **idempotent** |
| Integrate | `sql/views.sql` | `company_quarter_macro` joins EDGAR and FRED in Athena SQL (tables in the Glue Data Catalog) |
| Schedule | `infra/template.yaml` | EventBridge schedule on each function, daily 17:00 UTC |

## 5.2 Why this works beyond a single run
- Scheduled daily (EventBridge), no manual step.
- Idempotent: same-day re-run overwrites the same S3 keys (checked in `tests/test_handlers.py`).
- Append-only snapshots + `*_latest` views: history is kept, restatements and FRED revisions are handled.
- Partition projection: tomorrow's partition is queryable automatically.
- Failure handling: retry with backoff inside the functions, a run summary file per day (`logs/runs/`), CloudWatch metrics for the reliability KPI.
- Tests: `tests/test_transform.py` (every cleaning rule) and `tests/test_handlers.py` (both Lambdas end to end with a fake S3 and fake APIs), all pass locally.

## 5.3 Cleaning decisions and limitations (be ready to explain)
- Quarterly = duration of 80-100 days. **Q4 flows are not reported in a 10-Q** (they are inside the 10-K annual figure), so Q4 revenue/net income/EPS rows are absent. Possible extension: Q4 = annual - 9-month YTD.
- `operating_cash_flow` is reported **year-to-date** in 10-Qs; it is kept in `fundamentals` (with `period_days`) but excluded from the quarterly view.
- Fiscal quarters of 52/53-week companies end a few days into the next month; the view shifts `period_end` by -7 days before mapping to a calendar quarter.
- Macro series are averaged per calendar quarter (GDPC1 has one value per quarter).

## 5.4 Deployment
See README quick start. Local test without AWS: `python -m pytest tests`.

## 5.5 Execution evidence

Deployed in the AWS Academy Learner Lab, region us-east-1, stack `stockmacro`. Lake bucket: `stockmacro-lake-076625553389-us-east-1`.

### Run 1 (manual, 2026-12-03)
Both functions invoked by hand after deployment (the daily schedule was first set to 06:00 UTC, later moved to 17:00 UTC, see the schedule test below).

| Function | Result |
|---|---|
| `stockmacro-ingest-fred` | 5/5 series succeeded, 2,292 curated rows |
| `stockmacro-ingest-edgar` | 30/30 companies succeeded, 5,367 valid rows, 0 rejected rows |

Curated zone after run 1 (`aws s3 ls s3://<BUCKET>/curated/ --recursive`):

```
2026-12-03 21:50:47    1671240 curated/fundamentals/ingest_date=2026-12-03/data.jsonl
2026-12-03 21:50:47          0 curated/fundamentals_rejects/ingest_date=2026-12-03/data.jsonl
2026-12-03 21:50:16     147492 curated/macro/ingest_date=2026-12-03/data.jsonl
```

KPI queries (`sql/kpi_queries.sql`, run with `scripts/run_sql.py`):

| KPI | Result after run 1 |
|---|---|
| Freshness | 0 new filings so far: it can only count filings that first appear after the first load, so it fills in from day 2 |
| Correctness | 0 invalid of 5,367 = 0.0 % (target < 1 %) |
| Coverage | 26 of 30 companies = 86.7 % (target >= 90 %), see interpretation |

### Schedule test and lab limitation (2026-12-04)
The first scheduled run (06:00 UTC on 2026-12-04) happened while no lab session was open. Evidence from CloudWatch:

| Check | Result |
|---|---|
| EventBridge `TriggeredRules` / `Invocations` at 06:00 UTC | 1 / 1, `FailedInvocations` 0: the schedule fired and delivered the call |
| Lambda `Errors` at 06:00 UTC | 3 per function (1 attempt + 2 automatic async retries), no log stream, no data written |
| Manual runs at ~08:45 UTC with the session open | succeeded (30/30 companies, 5/5 series) |
| Scheduled test at 08:50 UTC with the session open (rule temporarily set to that minute) | succeeded: new log stream, `curated/.../ingest_date=2026-12-04/` files rewritten at 08:50:37 and 08:50:58 |
| Controlled test at 11:03 UTC: rule set to that minute, lab session ended just before | failed: Lambda `Errors` = 3 in that 5-minute window, S3 files unchanged (still the 08:50 timestamps) |

Conclusion: the pipeline and the schedule work, but in the AWS Academy Learner Lab the functions only execute successfully while a lab session is open. This was reproduced in a controlled test (same schedule, same code: success with a session open at 08:50, failure with the session ended at 11:03). The internal reason is not visible from inside the lab: the failed attempts leave no logs. The schedule was therefore moved to 17:00 UTC (18:00 local time), when a session is open. This is a limitation of the lab environment, not of the design: in a normal AWS account the same template runs unattended. The failed 06:00 run counts against the reliability KPI (1 failed run of the first days) and is reported as such.

### Manual runs and backfill (point-in-time replay)
Because the lab only executes the functions while a session is open, some days were produced by invoking the functions by hand. Every run summary (`logs/runs/<source>/ingest_date=.../summary.json`) records how the run was started in the field `trigger`:

| trigger | Meaning |
|---|---|
| `schedule` | started by the EventBridge rule (real scheduled run, session open) |
| `manual` | invoked by hand for today's date |
| `backfill` | invoked by hand with `ingest_date` in the past: a **replay** of that day |

A backfill is a point-in-time replay, not a copy of today's data under an old label:
- **EDGAR:** every fact carries its filing date (`filed`). In a backfill run, facts filed after the `ingest_date` are dropped in the curated zone, so the curated table contains what it would have contained on that day. The raw file stays the unchanged API response. The "future period" rule is evaluated against the replay date.
- **FRED:** the API is called with `realtime_start` = `realtime_end` = the replay date (vintage data), so the series are returned as they were published on that day.

What this means for the KPIs: replayed days show how the data would have grown day by day (new filings, new FRED observations), which demonstrates the daily append-only design and the `*_latest` views. They do **not** measure the real pipeline: in a replay a filing appears on the day it was filed, so freshness is trivially 0 days. Freshness is therefore evaluated only on real runs (`trigger` = `schedule` or `manual`), and replayed days are labelled as such in this document.

### Daily runs, 2026-12-03 to 2026-12-10
Source: Lambda return values and the run summaries; row counts from `stockmacro.fundamentals` (EDGAR) and the FRED summary.

| ingest_date | How produced | FRED rows | EDGAR valid rows | Distinct filings | Rejected |
|---|---|---|---|---|---|
| 2026-12-03 | manual (first run; the `trigger` field did not exist yet) | 2,292 (5 series) | 5,367 | 781 | 0 |
| 2026-12-04 | manual at ~08:45 UTC, then rewritten by the scheduled test at 08:50 UTC | 2,292 (5 series) | 5,367 | 781 | 0 |
| 2026-12-05 | backfill (replay, 7 series) | 6,257 | 5,367 | 781 | 0 |
| 2026-12-06 | backfill (replay, 7 series) | 6,257 | 5,367 | 781 | 0 |
| 2026-12-07 | backfill (replay, 7 series) | 6,260 | 5,367 | 781 | 0 |
| 2026-12-08 | backfill (replay, 7 series) | 6,263 | 5,367 | 781 | 0 |
| 2026-12-09 | backfill (replay, 7 series) | 6,266 | 5,375 | 782 | 0 |
| 2026-12-10 | manual (7 series) | 6,266 | 5,375 | 782 | 0 |

All runs succeeded: 30 of 30 companies every time, and all FRED series (5 of 5 on 12-03 and 12-04, 7 of 7 from 12-05 on). The FRED row counts are not comparable across the 12-04/12-05 boundary because two series were added.

Scheduled attempts (EventBridge) and their outcome, from CloudWatch `Errors` (3 = one attempt plus two automatic retries):

| Scheduled attempt (UTC) | Lab session | Outcome |
|---|---|---|
| 2026-12-04 06:00 | closed | failed (3 errors per function, no logs, no data) |
| 2026-12-04 08:50 | open (test, rule set to that minute) | succeeded |
| 2026-12-04 11:03 | deliberately closed (test) | failed |
| 2026-12-04 17:00 | closed | failed |
| 2026-12-05 to 2026-12-09, 17:00 | closed | failed (one attempt per day) |

### Added series (2026-12-10)
Because only `DGS10` changed daily, two more daily FRED series were added: `DGS2` (2-year Treasury yield) and `T10Y2Y` (10-year minus 2-year spread, a common recession indicator). It needed no code change beyond the default list: the `FRED_SERIES` environment variable of `ingest_fred` and two columns in `macro_quarterly` / `company_quarter_macro`. The series exist in the partitions from 2026-12-05 onwards (the 12-03 and 12-04 partitions were produced by the real early runs and left untouched; `macro_latest` takes the latest snapshot per series and date, so the join is not affected). The FRED row counts in the daily-runs table are 2,292 for the original 5 series (12-03, 12-04) and 6,257 to 6,266 with 7 series (12-05 on).

TODO: after the re-run, add the FRED row counts per day with 7 series.

### Interpretation
- **The data changes over time, as expected for these sources.** FRED rows grow from 6,257 (12-05) to 6,266 (12-10), with 7 series: `DGS10`, `DGS2` and `T10Y2Y` (daily series) each get a new value on most weekdays, the other four are monthly or quarterly, so the weekday increments are +3. The increments are consistent with weekday publishing: no change between 12-05 and 12-06, then +3 on each of Monday 12-07, Tuesday 12-08 and Wednesday 12-09 (one new value per daily series), none on Thursday 12-10 yet. EDGAR stays at 781 filings until 12-08 and gains 1 filing (+8 facts) in the 12-09 snapshot, as companies file only a few times a year. The filing is NVIDIA's 10-Q (accession 0001045810-26-000101), filed 2026-12-09.
- **Correctness:** 0 rejected rows of 5,375 on every day, 0.0 % against the 1 % target. The validation rules exist and are proven by unit tests, but the live data produced no violations. The 1 % target was a placeholder; the measured value is 0.0 %.
- **Freshness:** the KPI query reports 1 new filing, 0 days lag, 100 % within 1 day. This number is an artefact of the replay and must not be presented as a result: in a replay a filing appears on the day it was filed, so the lag is 0 by construction. On real runs the first snapshot containing the filing is the manual run of 12-10, and the filing date is 12-09, so the real lag is **1 day**, within the target of <= 1 calendar day. This is a sample of one filing, so it shows that the measurement works, not a statistically meaningful rate. It also shows what the lab limitation costs: with a daily schedule that really runs, the lag could be shorter than the time between lab sessions.
- **Reliability:** 1 of 9 scheduled attempts succeeded. All 8 failures happened with no lab session open (confirmed by a controlled test and by other students). Every run executed with a session open succeeded, 100 % of the manual, backfill and scheduled runs in the table above. In an ordinary AWS account the same template runs without a session, so the raw figure reflects the lab, not the design.
- **Coverage:** 26 of 30 companies (86.7 %) have all four quarterly metrics for their latest quarter, below the 90 % target. A diagnostic query on `company_quarter_macro` (companies where any metric of the latest quarter is NULL) identified the four, and two causes:
  - **Fiscal Q4 (3 companies):** Apple (latest period 2026-09-26), Visa (2026-09-30) and Disney (2026-10-03). Their latest period is a fiscal year-end; a 10-Q does not report Q4 flows (they are inside the annual 10-K figure), so only total assets exists for that date, see 5.3.
  - **Tag mapping gap (1 company):** JPMorgan: net income, EPS and total assets exist but revenue is missing, because banks report revenue under tags that are not in `config/tag_mapping.csv`.
  Possible fixes, not done because of time: derive Q4 as the annual value minus the 9-month year-to-date value, and add the bank revenue tags to the mapping. The KPI is reported as measured (86.7 %) instead of being redefined to pass.
- **Macro join:** `company_quarter_macro` returns one row per company and quarter with the macro context of the same calendar quarter. Example, Apple, 8 quarters up to the latest:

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

  Reading: over these 8 quarters Apple's net margin stays in a band of about 25 to 29 %, while the fed funds rate falls from about 4.65 % to about 3.6 %. No clear relationship can be claimed from 8 data points. The visible pattern is seasonal: the December (holiday) quarters have the highest margins (29.2 and 29.3 %). The NULL rows are the fiscal Q4 limitation described above.
