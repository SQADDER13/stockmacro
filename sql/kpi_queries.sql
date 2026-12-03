-- KPI 1: Freshness. Share of NEW filings (first seen after the initial backfill) that reached the
-- curated table within 1 calendar day of the filing date. `filed` has day granularity only.
WITH first_seen AS (
  SELECT accession, min(filed) AS filed, min(date(ingest_date)) AS first_ingest
  FROM stockmacro.fundamentals GROUP BY accession),
backfill AS (SELECT min(date(ingest_date)) AS d FROM stockmacro.fundamentals)
SELECT count(*) AS new_filings,
       avg(date_diff('day', filed, first_ingest)) AS avg_lag_days,
       max(date_diff('day', filed, first_ingest)) AS max_lag_days,
       100.0 * count_if(date_diff('day', filed, first_ingest) <= 1) / count(*) AS pct_within_1_day
FROM first_seen, backfill
WHERE first_ingest > backfill.d;

-- KPI 2: Correctness. Share of invalid records per daily load (target < 1 %).
-- LEFT JOIN from the valid rows, so days with zero rejects show 0 % instead of disappearing.
SELECT v.ingest_date, coalesce(r.rejected, 0) AS rejected, v.valid,
       round(100.0 * coalesce(r.rejected, 0) / (coalesce(r.rejected, 0) + v.valid), 3) AS invalid_pct
FROM (SELECT ingest_date, count(*) AS valid FROM stockmacro.fundamentals GROUP BY 1) v
LEFT JOIN (SELECT ingest_date, count(*) AS rejected FROM stockmacro.fundamentals_rejects GROUP BY 1) r
  ON r.ingest_date = v.ingest_date
ORDER BY 1 DESC;

-- Reject reasons (feeds the data-quality discussion)
SELECT reject_reason, metric, count(*) AS n
FROM stockmacro.fundamentals_rejects GROUP BY 1, 2 ORDER BY n DESC;

-- KPI 3 (reliability) is measured in CloudWatch, see docs/04-kpis.md.
-- KPI 4 (cost) is measured in Cost Explorer, see docs/04-kpis.md.

-- Bonus business KPI: coverage = companies having all 4 quarterly metrics for their latest quarter
SELECT count_if(revenue IS NOT NULL AND net_income IS NOT NULL AND total_assets IS NOT NULL AND eps_diluted IS NOT NULL) AS complete,
       count(*) AS companies
FROM (SELECT ticker, max_by(revenue, period_end) revenue, max_by(net_income, period_end) net_income,
             max_by(total_assets, period_end) total_assets, max_by(eps_diluted, period_end) eps_diluted
      FROM stockmacro.company_quarter_macro GROUP BY ticker);
