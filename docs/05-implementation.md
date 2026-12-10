# 5. Implementation

## 5.1 Data flow and code
| Step | File | What it does |
|---|---|---|
| Ingest EDGAR | `src/ingest_edgar.py` | Reads `watchlist.csv`, one call per company (`companyfacts`), ~5 req/s (SEC limit 10), User-Agent with contact, exponential backoff on 429/5xx, stores response **unchanged** at `raw/edgar/companyfacts/cik=.../ingest_date=YYYY-MM-DD/`. Fails the run only if more than 20 % of companies fail |
| Ingest FRED | `src/ingest_fred.py` | 5 series, API key from Secrets Manager (never logged), raw JSON to `raw/fred/series_id=.../ingest_date=.../`; fails the run if any series fails |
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

### Runs on later days
> TODO: after 5 or more days, add a table of daily runs here (date, both functions OK, valid/rejected rows) from the CloudWatch metrics (command in `04-kpis.md`) and `logs/runs/*/summary.json`, plus the schedule test result (did the 06:00 UTC run start without anyone opening the lab?).

### Interpretation
- **Correctness:** no record was rejected. The validation rules exist and are proven by unit tests (wrong unit, future period, negative assets, ...), but the live SEC data produced no violations in this sample. The measured invalid rate is 0.0 %, well below the 1 % target. The 1 % target was a placeholder and can now be replaced by the measured value as its basis.
- **Coverage:** 26 of 30 companies have all four quarterly metrics for their latest quarter, below the 90 % target. The cause of the 4 missing companies has not been analysed yet. Likely causes: fiscal year-end quarters (Q4 flows are not reported in a 10-Q, see 5.3) or companies that report revenue under tags that are not in `tag_mapping.csv` (for example banks). Possible fix: extend the tag mapping.
- **Macro join:** TODO, add one result of `company_quarter_macro` (for example net margin against the fed funds rate) once the screenshot is taken.
