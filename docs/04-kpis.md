# 4. KPIs

| # | KPI | Target | Basis / reference | Measured how in this pipeline |
|---|---|---|---|---|
| 1 | **Freshness**: share of new filings in the curated table within 1 calendar day of the filing date | >= 95 % within 1 day | Daily schedule (own design). SEC publishes filings to the XBRL APIs shortly after dissemination: https://www.sec.gov/search-filings/edgar-application-programming-interfaces | `sql/kpi_queries.sql` #1: `filed` (from SEC) vs first `ingest_date` that contains the accession number. Backfill day excluded |
| 2 | **Correctness**: invalid records in curated data | < 1 % | Own threshold, to be confirmed with the week-3 sample | `sql/kpi_queries.sql` #2: rows in `fundamentals_rejects` / (valid + rejected) per daily load; reasons broken down by rule |
| 3 | **Reliability**: successful daily runs | >= 98 % | Component SLAs of Lambda, S3, Athena are 99.9 % or higher (check current numbers at https://aws.amazon.com/legal/service-level-agreements/); retries on top | CloudWatch `AWS/Lambda` metrics `Invocations` and `Errors` of both functions (command below); also the `logs/runs/.../summary.json` file written by every run |
| 4 | **Cost**: monthly AWS cost | <= estimate + 10 % (about 2.1 USD) | AWS Pricing Calculator estimate about 1.90 USD | Cost Explorer (filter by service), checked manually |
| 5 | *(business)* **Coverage**: companies with all 4 quarterly metrics for their latest quarter | >= 90 % | Tag inconsistency risk from the deck | `sql/kpi_queries.sql` last query |

```bash
for FN in stockmacro-ingest-edgar stockmacro-ingest-fred stockmacro-ingest-yahoo; do
  for M in Invocations Errors; do
    aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name $M \
      --dimensions Name=FunctionName,Value=$FN --start-time 2026-12-04T00:00:00Z --end-time 2027-03-04T00:00:00Z \
      --period 86400 --statistics Sum --region us-east-1
  done
done
```
Daily success rate = 1 - Errors / Invocations (a day counts as successful only if all three functions succeeded).

## KPIs of the third source (Yahoo prices, added 2026-12-10)
Price coverage (30 of 30 tickers with a bar on the latest trading day), price freshness (at most 1 trading day between load and newest bar) and price correctness (< 1 % rejected rows), with queries in `sql/kpi_prices.sql`. Targets, basis and the honest status (no real-run results yet) are in `07-yahoo-finance-extension.md`. The reliability KPI now covers three functions, and Yahoo is the most likely one to fail because it is unofficial.

## Notes you must be able to defend
- `filed` has **day** granularity, so "under 24 h" is measured as "<= 1 calendar day". A filing made after the 17:00 UTC run is picked up the next day.
- The deck says "90 days" for reliability, but the project lasts 6 weeks: report the observed window (e.g. 14-30 runs) and say so.
- The 1 % correctness target was a placeholder. First measured value: 0.0 % (0 of 5,367, run 1). The coverage target of 90 % was not met in run 1 (86.7 %), see `05-implementation.md`.
