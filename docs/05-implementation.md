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

## 5.5 Execution evidence (fill in with REAL output, do not invent)
> Run the pipeline for at least 5 consecutive days (or trigger it manually on different dates) and paste:

1. CloudWatch `Invocations`/`Errors` per day (command in `04-kpis.md`) or `aws s3 ls s3://<BUCKET>/logs/runs/ --recursive` -> one summary file per daily run
2. S3 listing showing several `ingest_date=` partitions: `aws s3 ls s3://<BUCKET>/curated/fundamentals/`
3. KPI query outputs (freshness, correctness) and a screenshot of the Athena result of the macro join
4. One rejected-record example from `fundamentals_rejects` and what rule caught it

### Interpretation (write after you see the results)
- Which companies/metrics had missing tags? What did the tag mapping change?
- What was the observed invalid-record rate vs the 1 % target?
- What does the macro join show (e.g. net margin vs fed funds rate over quarters)?
