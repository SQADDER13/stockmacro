# 3. Pipeline architecture and costs

## Architecture: a daily serverless batch

```
EventBridge (daily 17:00 UTC)
   |-- Lambda ingest_edgar --> S3 raw/edgar (unchanged JSON) --> clean + validate --> S3 curated (fundamentals, fundamentals_rejects)
   |-- Lambda ingest_fred  --> S3 raw/fred  (unchanged JSON) --> clean            --> S3 curated (macro)
   |-- Lambda ingest_yahoo --> S3 raw/yahoo (unchanged JSON) --> clean + validate --> S3 curated (prices, prices_rejects)
                                   curated JSON Lines, partitioned by ingest_date
                                   --> Athena + AWS Glue Data Catalog (tables, views, SQL join EDGAR x FRED x Yahoo, KPI queries)
Security / ops: IAM role (LabRole in the lab), private encrypted bucket (SSE-S3), FRED key in Secrets Manager, logs in CloudWatch
```

Three independent sources feed one lake. A raw zone keeps every response unchanged; a curated zone holds validated JSON Lines; Athena and the Glue Data Catalog turn them into SQL tables and views.

## Design decisions

| Decision | Why it is the right fit |
|---|---|
| Batch, not streaming | Filings are quarterly, macro data monthly or daily; one daily run delivers the 24-hour goal |
| Serverless, not a cluster | A few MB per day; pay per use, nothing to operate |
| Cleaning inside the Lambdas | Each load is about 30 JSON documents. Plain, unit-tested Python (`src/transform.py`) runs in seconds with no Spark start-up. The same functions move into a Glue job unchanged if volume grows |
| Lake (raw + curated) | Raw JSON is kept as received, so any run can be audited and replayed |
| Curated as JSON Lines | Athena reads JSON natively and the Lambda package stays dependency-free |
| Append-only daily snapshots + `*_latest` views | History is preserved (restatements, FRED revisions, first-seen date for the freshness KPI) and re-runs are idempotent |
| Partition projection in Athena | New daily partitions are queryable without crawlers or `MSCK REPAIR` |
| One scheduled function per source | Sources are independent, so a problem with one never stops the other two |
| Yahoo via its chart endpoint with `urllib` | Same style as the EDGAR and FRED calls, no pandas or native libraries in the package. See `07-yahoo-finance-extension.md` |

## How the design supports the business goals

- **Fresh:** daily schedule with retry and backoff on API errors; freshness KPI measured from the data itself.
- **Trustworthy:** validation rules, rejects table, correctness KPI, immutable raw zone.
- **Integrated:** `company_quarter_macro` joins EDGAR and FRED in SQL on the calendar quarter; `company_quarter_market` adds the Yahoo prices.
- **Cheap:** no always-on component, everything is pay per use.

## Costs (AWS Pricing Calculator, us-east-1)

| Service | Monthly (USD) | Assumption |
|---|---|---|
| Lambda | 0.00 | 3 functions, 90 invocations per month, 256 MB to 1 GB, about 1 minute each (free tier) |
| S3 | 0.02 | 1 GB Standard |
| Athena | 1.48 | 10 queries per day, about 1 GB scanned each (conservative; real scans are megabytes) |
| Secrets Manager | 0.40 | 1 secret |
| CloudWatch logs | about 0.00 | Free tier |
| **Total** | **about 1.90** | |

**Actual cost, 1-10 December 2026 (AWS Billing console): 0.08 USD.**

Cost control: the Athena workgroup caps every query at 10 GB scanned.

Services chosen deliberately for simplicity and cost: no QuickSight (24 USD per month), Glue ETL job, Step Functions, KMS key, CloudWatch alarms/SNS or AWS Budgets.

Environment: AWS Academy Learner Lab, region us-east-1. IAM role creation is managed by the lab, so all three functions use the pre-made `LabRole`; costs are covered by the lab credit.
