# 3. Pipeline architecture and costs

```
EventBridge (daily 06:00 UTC)
   -> Step Functions
        |-- Lambda ingest_edgar --\
        |                          >-- S3 raw (unchanged JSON, partitioned by ingest_date)
        |-- Lambda ingest_fred  --/
        -> Glue job curate (clean, validate, dedupe)
             -> S3 curated (Parquet: fundamentals, fundamentals_rejects, macro)
                  -> Athena (views, SQL join EDGAR x FRED, KPI queries)
Security / ops: IAM least privilege, encrypted private bucket (SSE-S3), FRED key in Secrets Manager
```

## Design decisions
| Decision | Why |
|---|---|
| Batch, not streaming | Filings are quarterly, macro data monthly/daily; a daily run is enough for the 24 h goal |
| Serverless, not a cluster | Data is tiny (MBs); pay per use |
| Lake (raw + curated), not warehouse | Raw JSON kept unchanged, so any run can be audited and replayed |
| Step Functions to orchestrate | Glue must only start after both ingests succeeded; gives retries, run history and the metrics used for the reliability KPI. *(Added versus the original deck, negligible cost, free tier covers ~4,000 transitions/month)* |
| Append-only daily snapshots + "latest" views | Keeps history (restatements, FRED revisions, first-seen date for the freshness KPI) and makes reruns idempotent |
| Partition projection in Athena | New daily partitions are queryable without crawlers or `MSCK REPAIR` |

## How the design supports the business goals
- *Fresh*: schedule + retries; freshness KPI measured from the data itself.
- *Trustworthy*: validation rules, rejects table, correctness KPI, immutable raw zone.
- *Integrated*: `company_quarter_macro` joins EDGAR and FRED in SQL on calendar quarter.
- *Cheap*: see below; no always-on component, everything is pay per use.

## Costs (AWS Pricing Calculator, eu-central-1)
Estimate to be confirmed in the calculator (replace screenshots in `docs/img/`): about **2.8 USD / month**.

| Service | Monthly (USD) | Assumption |
|---|---|---|
| Lambda | 0.00 | 1,200 requests/month, 512 MB (free tier) |
| S3 | 0.02 | 1 GB Standard |
| Glue | 0.88 | 2 DPU, 2 min/day |
| Athena | 1.48 | 10 queries/day, ~1 GB scanned each |
| Secrets Manager | 0.40 | 1 secret |
| Step Functions, CloudWatch logs | ~0.00 | Free tier |
| **Total** | **~2.78** | |

Control: Athena workgroup scan limit of 10 GB per query. No dashboard service is used: results are shown through Athena queries.
> Deliberately left out to keep the pipeline simple: QuickSight (24 USD/month), KMS key, CloudWatch alarms/SNS, AWS Budgets. Failures are visible in the Step Functions execution history.
