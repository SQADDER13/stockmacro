# 5. Implementation

## 5.1 Data flow and code
| Step | File | What it does |
|---|---|---|
| Ingest EDGAR | `src/ingest_edgar/app.py` | Reads `watchlist.csv`, one call per company (`companyfacts`), ~5 req/s (SEC limit 10), User-Agent with contact, exponential backoff on 429/5xx, stores response **unchanged** at `raw/edgar/companyfacts/cik=.../ingest_date=YYYY-MM-DD/`. Fails the run only if more than 20 % of companies fail |
| Ingest FRED | `src/ingest_fred/app.py` | 5 series, API key from Secrets Manager (never logged), raw JSON to `raw/fred/series_id=.../ingest_date=.../` |
| Clean + validate | `glue/transform.py` | XBRL tag mapping with priority (e.g. `RevenueFromContract...` over legacy `Revenues`), keep 10-Q/10-K only, unit check, rules (missing value, period end before start, future period, negative assets/revenue, missing filing reference), de-duplicate restatements (latest filing wins), FRED `.` dropped |
| Curate | `glue/curate_job.py` | Spark job for one `ingest_date`; writes Parquet; dynamic partition overwrite = **idempotent** re-runs |
| Integrate | `sql/views.sql` | `company_quarter_macro` joins EDGAR and FRED in Athena SQL |
| Orchestrate | `infra/statemachine.asl.json` | Parallel ingest -> Glue; retries; scheduled by EventBridge |
| Operate | `infra/template.yaml` | Infrastructure as code: bucket, Lambdas, Glue job, Athena workgroup, state machine, schedule |

## 5.2 Why this works beyond a single run
- Scheduled daily (EventBridge), no manual step.
- Idempotent: same-day re-run overwrites the same S3 keys and the same partition.
- Append-only snapshots + `*_latest` views: history is kept, restatements and FRED revisions are handled.
- Partition projection: tomorrow's partition is queryable automatically.
- Failure handling: retries in Step Functions; every execution and its status stay in the execution history.
- Unit tests for every cleaning rule (`tests/test_transform.py`, 7 tests, all pass locally).

## 5.3 Cleaning decisions and limitations (be ready to explain)
- Quarterly = duration of 80-100 days. **Q4 flows are not reported in a 10-Q** (they are inside the 10-K annual figure), so Q4 revenue/net income/EPS rows are absent. Possible extension: Q4 = annual - 9-month YTD.
- `operating_cash_flow` is reported **year-to-date** in 10-Qs; it is kept in `fundamentals` (with `period_days`) but excluded from the quarterly view.
- Fiscal quarters of 52/53-week companies end a few days into the next month; the view shifts `period_end` by -7 days before mapping to a calendar quarter.
- Macro series are averaged per calendar quarter (GDPC1 has one value per quarter).

## 5.4 Deployment
See README quick start. Local test without AWS: `python -m pytest tests`.

## 5.5 Execution evidence (fill in with REAL output, do not invent)
> Run the pipeline for at least 5 consecutive days (or trigger it manually on different dates) and paste:

1. `aws stepfunctions list-executions --state-machine-arn <ARN> --max-items 10` -> table of daily executions (date, status)
2. S3 listing showing several `ingest_date=` partitions: `aws s3 ls s3://<BUCKET>/curated/fundamentals/`
3. KPI query outputs (freshness, correctness) and a screenshot of the Athena result of the macro join
4. One rejected-record example from `fundamentals_rejects` and what rule caught it

### Interpretation (write after you see the results)
- Which companies/metrics had missing tags? What did the tag mapping change?
- What was the observed invalid-record rate vs the 1 % target?
- What does the macro join show (e.g. net margin vs fed funds rate over quarters)?
