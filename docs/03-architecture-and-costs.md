# 3. Pipeline architecture and costs

```
EventBridge (daily 17:00 UTC)
   |-- Lambda ingest_edgar --> S3 raw/edgar (unchanged JSON)  --> clean + validate --> S3 curated (fundamentals, fundamentals_rejects)
   |-- Lambda ingest_fred  --> S3 raw/fred  (unchanged JSON)  --> clean            --> S3 curated (macro)
   |-- Lambda ingest_yahoo --> S3 raw/yahoo (unchanged JSON)  --> clean + validate --> S3 curated (prices, prices_rejects)
                                        curated JSON Lines, partitioned by ingest_date
                                        -> Athena + AWS Glue Data Catalog (tables, views, SQL join EDGAR x FRED x Yahoo, KPI queries)
Security / ops: IAM role (LabRole in the lab), private encrypted bucket (SSE-S3), FRED key in Secrets Manager, logs in CloudWatch
```

## Design decisions
| Decision | Why |
|---|---|
| Batch, not streaming | Filings are quarterly, macro data monthly/daily; a daily run is enough for the 24 h goal |
| Serverless, not a cluster | Data is tiny (a few MB per day); pay per use |
| Cleaning inside the Lambdas, no Spark job | Each load is ~30 JSON documents; a Glue/Spark job would add start-up time, cost and moving parts without benefit. The cleaning code is plain Python (`src/transform.py`) and unit-tested. If volume grew (thousands of companies), the same functions move into a Glue job unchanged |
| Lake (raw + curated), not warehouse | Raw JSON kept unchanged, so any run can be audited and replayed |
| Curated as JSON Lines, not Parquet | Lambda has no Parquet library by default and the volume is small; Athena reads JSON natively. Parquet would be the choice at larger scale |
| Append-only daily snapshots + "latest" views | Keeps history (restatements, FRED revisions, first-seen date for the freshness KPI) and makes reruns idempotent |
| Partition projection in Athena | New daily partitions are queryable without crawlers or `MSCK REPAIR` |
| No orchestrator | The three sources are independent, so three scheduled functions are enough. A failing source (e.g. Yahoo blocking) does not stop the other two |
| Yahoo via its chart endpoint with `urllib`, not the `yfinance` package | Same style as the EDGAR and FRED calls, no pandas/numpy/native dependencies in the Lambda package. See `07-yahoo-finance-extension.md` |

## How the design supports the business goals
- *Fresh*: daily schedule + retry/backoff on API errors; freshness KPI measured from the data itself.
- *Trustworthy*: validation rules, rejects table, correctness KPI, immutable raw zone.
- *Integrated*: `company_quarter_macro` joins EDGAR and FRED in SQL on calendar quarter, `company_quarter_market` adds the Yahoo prices.
- *Cheap*: see below; no always-on component, everything is pay per use.

## Costs (AWS Pricing Calculator, us-east-1)
Estimate to be confirmed in the calculator (replace screenshots in `docs/img/`): about **1.9 USD / month**.

| Service | Monthly (USD) | Assumption |
|---|---|---|
| Lambda | 0.00 | 3 functions, 90 invocations/month, 256 MB to 1 GB, ~1 min each (free tier) |
| S3 | 0.02 | 1 GB Standard |
| Athena | 1.48 | 10 queries/day, ~1 GB scanned each (conservative; real scans are MBs) |
| Secrets Manager | 0.40 | 1 secret |
| CloudWatch logs | ~0.00 | Free tier |
| **Total** | **~1.90** | |

Environment: AWS Academy Learner Lab (regions limited to us-east-1/us-west-2, IAM role creation blocked, so all three functions use the pre-made `LabRole`). Costs are covered by the lab credit.

Control: Athena workgroup scan limit of 10 GB per query.
> Deliberately left out to keep the pipeline simple: QuickSight (24 USD/month), Glue ETL job, Step Functions, KMS key, CloudWatch alarms/SNS, AWS Budgets.
