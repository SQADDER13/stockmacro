-- Daily snapshots are append-only; these views return the current truth.

-- 1) Latest version of every fact (handles restatements in later filings)
CREATE OR REPLACE VIEW stockmacro.fundamentals_latest AS
SELECT ticker, cik, metric, period_start, period_end, period_days, value, unit, form, fy, fp, filed, accession
FROM (
  SELECT f.*, row_number() OVER (
           PARTITION BY cik, metric, period_start, period_end
           ORDER BY filed DESC, ingest_date DESC) AS rn
  FROM stockmacro.fundamentals f)
WHERE rn = 1;

-- 2) Latest FRED value per observation (FRED revises history, e.g. GDP)
CREATE OR REPLACE VIEW stockmacro.macro_latest AS
SELECT series_id, obs_date, value
FROM (
  SELECT m.*, row_number() OVER (PARTITION BY series_id, obs_date ORDER BY ingest_date DESC) AS rn
  FROM stockmacro.macro m)
WHERE rn = 1;

-- 3) Macro on a calendar-quarter grain (daily/monthly series averaged, GDP has 1 value per quarter)
CREATE OR REPLACE VIEW stockmacro.macro_quarterly AS
SELECT date_trunc('quarter', obs_date) AS quarter_start,
       max(IF(series_id = 'FEDFUNDS', q_value)) AS fed_funds_rate,
       max(IF(series_id = 'CPIAUCSL', q_value)) AS cpi_index,
       max(IF(series_id = 'UNRATE',   q_value)) AS unemployment_rate,
       max(IF(series_id = 'GDPC1',    q_value)) AS real_gdp,
       max(IF(series_id = 'DGS10',    q_value)) AS treasury_10y,
       max(IF(series_id = 'DGS2',     q_value)) AS treasury_2y,
       max(IF(series_id = 'T10Y2Y',   q_value)) AS yield_spread_10y_2y
FROM (
  SELECT series_id, date_trunc('quarter', obs_date) AS q, avg(value) AS q_value, min(obs_date) AS obs_date
  FROM stockmacro.macro_latest GROUP BY 1, 2)
GROUP BY 1;

-- 4) THE INTEGRATION VIEW (EDGAR x FRED): one row per company and quarter, with macro context.
-- 52/53-week fiscal calendars end a few days into the next month (e.g. Apple: 1 Apr 2023), so the
-- period end is shifted back 7 days before it is mapped to a calendar quarter.
CREATE OR REPLACE VIEW stockmacro.company_quarter_macro AS
WITH q AS (
  SELECT ticker, cik, period_end,
         date_trunc('quarter', date_add('day', -7, period_end)) AS quarter_start,
         max(IF(metric = 'revenue',      value)) AS revenue,
         max(IF(metric = 'net_income',   value)) AS net_income,
         max(IF(metric = 'total_assets', value)) AS total_assets,
         max(IF(metric = 'eps_diluted',  value)) AS eps_diluted
  FROM stockmacro.fundamentals_latest
  WHERE metric <> 'operating_cash_flow'                       -- reported year-to-date, see docs
    AND (period_start IS NULL OR period_days BETWEEN 80 AND 100) -- quarterly durations or balance-sheet instants
  GROUP BY 1, 2, 3, 4)
SELECT q.*, round(100.0 * net_income / NULLIF(revenue, 0), 2) AS net_margin_pct,
       m.fed_funds_rate, m.cpi_index, m.unemployment_rate, m.real_gdp, m.treasury_10y, m.treasury_2y, m.yield_spread_10y_2y
FROM q LEFT JOIN stockmacro.macro_quarterly m ON m.quarter_start = q.quarter_start;
