# 5. Implementation

## 5.1 Data flow and code
| Step | File | What it does |
|---|---|---|
| Ingest EDGAR | `src/ingest_edgar.py` | Reads `watchlist.csv`, one call per company (`companyfacts`), ~5 req/s (SEC limit 10), User-Agent with contact, exponential backoff on 429/5xx, stores response **unchanged** at `raw/edgar/companyfacts/cik=.../ingest_date=YYYY-MM-DD/`. Fails the run only if more than 20 % of companies fail |
| Ingest FRED | `src/ingest_fred.py` | 5 series, API key from Secrets Manager (never logged), raw JSON to `raw/fred/series_id=.../ingest_date=.../`; fails the run if any series fails |
| Clean + validate | `src/transform.py` | XBRL tag mapping with priority (e.g. `RevenueFromContract...` over legacy `Revenues`), keep 10-Q/10-K only, unit check, rules (missing value, period end before start, future period, negative assets/revenue, missing filing reference), de-duplicate restatements (latest filing wins), FRED `.` dropped. Called by both Lambdas right after the raw file is stored |
| Curate | `src/ingest_edgar.py`, `src/ingest_fred.py` | Writes JSON Lines to `curated/fundamentals/`, `curated/fundamentals_rejects/`, `curated/macro/`, one file per `ingest_date` => same key on re-run = **idempotent** |
| Integrate | `sql/views.sql` | `company_quarter_macro` joins EDGAR and FRED in Athena SQL (tables in the Glue Data Catalog) |
| Schedule | `infra/template.yaml` | EventBridge schedule on each function, daily 06:00 UTC |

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
Both functions invoked by hand after deployment (the daily schedule takes over from 2026-12-04, 06:00 UTC).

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

### Runs on later days
> TODO: after 5 or more days, add a table of daily runs here (date, both functions OK, valid/rejected rows) from the CloudWatch metrics (command in `04-kpis.md`) and `logs/runs/*/summary.json`, plus the schedule test result (did the 06:00 UTC run start without anyone opening the lab?).

### Interpretation
- **Correctness:** no record was rejected. The validation rules exist and are proven by unit tests (wrong unit, future period, negative assets, ...), but the live SEC data produced no violations in this sample. The measured invalid rate is 0.0 %, well below the 1 % target. The 1 % target was a placeholder and can now be replaced by the measured value as its basis.
- **Coverage:** 26 of 30 companies have all four quarterly metrics for their latest quarter, below the 90 % target. The cause of the 4 missing companies has not been analysed yet. Likely causes: fiscal year-end quarters (Q4 flows are not reported in a 10-Q, see 5.3) or companies that report revenue under tags that are not in `tag_mapping.csv` (for example banks). Possible fix: extend the tag mapping.
- **Macro join:** TODO, add one result of `company_quarter_macro` (for example net margin against the fed funds rate) once the screenshot is taken.
