# 4. KPIs

Six KPIs turn the business goals into numbers the pipeline measures itself. Every KPI has a target, a reference for that target, a query or metric that produces it, and a measured value.

| # | KPI | Target | Basis / reference | Measured how in this pipeline | Measured |
|---|---|---|---|---|---|
| 1 | **Freshness**: new filings in the curated table within 1 calendar day of the filing date | New filing <= 1 day | Daily schedule (own design). SEC publishes filings to the XBRL APIs shortly after dissemination: https://www.sec.gov/search-filings/edgar-application-programming-interfaces | `sql/kpi_queries.sql` #1: `filed` (from SEC) against the first `ingest_date` that contains the accession number | **1 day** (NVIDIA 10-Q, filed 2026-12-09, in the 2026-12-10 load) |
| 2 | **Correctness**: invalid records in curated data | < 1 % rejected | Own threshold | `sql/kpi_queries.sql` #2: `fundamentals_rejects` / (valid + rejected) per daily load, reasons broken down by rule | **0.0 %** (0 of 5,375 EDGAR rows; 0 of 37,590 and 0 of 630 price rows) |
| 3 | **Reliability**: successful runs | >= 98 % | Lambda, S3 and Athena component SLAs are 99.9 % or higher (https://aws.amazon.com/legal/service-level-agreements/), plus retries on top | CloudWatch `AWS/Lambda` metrics `Invocations` and `Errors` per function; `logs/runs/.../summary.json` written by every run | Every executed load succeeded: 8 of 8 EDGAR, 8 of 8 FRED, 2 of 2 Yahoo |
| 4 | **Cost**: monthly AWS cost | <= estimate + 10 % (about 2.1 USD) | AWS Pricing Calculator estimate of about 1.90 USD | Cost Explorer, filtered by service | **0.08 USD** for 1-10 December |
| 5 | **Coverage** *(business)*: companies with all four quarterly metrics for their latest quarter | >= 90 % | Tag consistency across issuers | `sql/kpi_queries.sql`, last query | **86.7 %** (26 of 30) |
| 6 | **Price coverage** *(business)*: tickers with a bar on the latest trading day | 30 of 30 | Watchlist size | `sql/kpi_prices.sql` | **30 of 30** (latest trading day 2026-12-09) |

## How the pipeline measures them

```bash
for FN in stockmacro-ingest-edgar stockmacro-ingest-fred stockmacro-ingest-yahoo; do
  for M in Invocations Errors; do
    aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name $M \
      --dimensions Name=FunctionName,Value=$FN --start-time 2026-12-04T00:00:00Z --end-time 2027-03-04T00:00:00Z \
      --period 86400 --statistics Sum --region us-east-1
  done
done
```

A day counts as successful when all three functions succeed: success rate = 1 - Errors / Invocations.

- **Freshness** is evaluated on real runs (`trigger` = `schedule` or `manual`). The `filed` field has day granularity, so "under 24 hours" is measured as "at most 1 calendar day". A filing made after the 17:00 UTC run is picked up the next day.
- **Correctness** is calculated per daily load, with rejects broken down by rule, so a rule that starts to fire is visible immediately.
- **Coverage** reads the latest quarter of each company in `company_quarter_macro`. The four companies below 100 % are Apple, Visa and Disney (their latest period is a fiscal year-end, which a 10-Q reports with balance-sheet data only) and JPMorgan (banks report revenue under their own tags).

## KPIs of the Yahoo price source

| KPI | Target | Measured on 2026-12-10 |
|---|---|---|
| Price coverage | 30 of 30 tickers with a bar on the latest trading day | 30 of 30 |
| Price freshness | At most 1 trading day between load and newest bar (3 calendar days after a weekend) | 1 day on both loads |
| Price correctness | Rejected share below 1 % | 0.0 % |

Queries are in `sql/kpi_prices.sql`; targets and basis are in [07-yahoo-finance-extension.md](07-yahoo-finance-extension.md).
