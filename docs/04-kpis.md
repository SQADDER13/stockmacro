# 4. KPIs

| # | KPI | Target | Basis / reference | Measured how in this pipeline |
|---|---|---|---|---|
| 1 | **Freshness**: share of new filings in the curated table within 1 calendar day of the filing date | >= 95 % within 1 day | Daily schedule (own design). SEC publishes filings to the XBRL APIs shortly after dissemination: https://www.sec.gov/search-filings/edgar-application-programming-interfaces | `sql/kpi_queries.sql` #1: `filed` (from SEC) vs first `ingest_date` that contains the accession number. Backfill day excluded |
| 2 | **Correctness**: invalid records in curated data | < 1 % | Own threshold, to be confirmed with the week-3 sample | `sql/kpi_queries.sql` #2: rows in `fundamentals_rejects` / (valid + rejected) per daily load; reasons broken down by rule |
| 3 | **Reliability**: successful daily runs | >= 98 % | Component SLAs of Lambda, Glue, S3, Step Functions, Athena are 99.9 % or higher (check current numbers at https://aws.amazon.com/legal/service-level-agreements/); retries on top | CloudWatch `AWS/States` metrics `ExecutionsSucceeded` / `ExecutionsStarted` (command below) |
| 4 | **Cost**: monthly AWS cost | <= estimate + 10 % (29 USD) | AWS Pricing Calculator estimate 26.38 USD | Cost Explorer (filter by tag or service) plus AWS Budgets alert |
| 5 | *(business)* **Coverage**: companies with all 4 quarterly metrics for their latest quarter | >= 90 % | Tag inconsistency risk from the deck | `sql/kpi_queries.sql` last query |

```bash
aws cloudwatch get-metric-statistics --namespace AWS/States --metric-name ExecutionsSucceeded \
  --dimensions Name=StateMachineArn,Value=<ARN> --start-time 2026-12-04T00:00:00Z --end-time 2027-03-04T00:00:00Z \
  --period 86400 --statistics Sum --region eu-central-1
```

## Notes you must be able to defend
- `filed` has **day** granularity, so "under 24 h" is measured as "<= 1 calendar day". A filing made after the 06:00 UTC run is picked up the next morning.
- The deck says "90 days" for reliability, but the project lasts 6 weeks: report the observed window (e.g. 14-30 runs) and say so.
- The 1 % correctness target is a placeholder until the real rate is measured; then replace the basis with the measured value.
