# 3. Pipeline architecture and costs

```
EventBridge (daily 06:00 UTC)
   -> Step Functions
        |-- Lambda ingest_edgar --\
        |                          >-- S3 raw (unchanged JSON, partitioned by ingest_date)
        |-- Lambda ingest_fred  --/
        -> Glue job curate (clean, validate, dedupe)
             -> S3 curated (Parquet: fundamentals, fundamentals_rejects, macro)
                  -> Athena (views, SQL join EDGAR x FRED) -> QuickSight
Security / ops: IAM least privilege, KMS-encrypted bucket, FRED key in Secrets Manager, CloudWatch alarms -> SNS, AWS Budgets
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
- *Cheap*: see below; QuickSight is about 90 % of the bill.

## Costs (AWS Pricing Calculator, eu-central-1)
Estimate: upfront 0.00 USD, **26.38 USD / month**, 316.56 USD / 12 months. Screenshots: `docs/img/`.

| Service | Monthly (USD) | Assumption |
|---|---|---|
| Lambda | 0.00 | 1,200 requests/month, 512 MB (free tier) |
| S3 | 0.02 | 1 GB Standard |
| Glue | 0.88 | 2 DPU, 2 min/day |
| Athena | 1.48 | 10 queries/day, ~1 GB scanned each |
| QuickSight | 24.00 | 1 Author, month-to-month |
| **Total shown** | **26.38** | KMS, Secrets Manager, CloudWatch, Step Functions are small and not in the screenshot |

Control: AWS Budgets alarm at 29 USD (estimate + 10 %), Athena workgroup scan limit of 10 GB per query.
> TODO before submitting: add the KMS key (~1 USD), Secrets Manager secret (~0.40 USD) and CloudWatch alarms (3 x 0.10 USD) to the calculator, otherwise the "estimate +10 %" KPI can fail on the first bill.
