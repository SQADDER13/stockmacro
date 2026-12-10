-- Price coverage: tickers with a bar on the latest trading day seen in the lake
SELECT count(DISTINCT ticker) AS tickers_with_latest_bar,
       (SELECT max(trade_date) FROM stockmacro.prices_latest) AS latest_trade_date
FROM stockmacro.prices_latest
WHERE trade_date = (SELECT max(trade_date) FROM stockmacro.prices_latest);

-- Price freshness per daily load: days between the load and the newest bar it contains
SELECT ingest_date, max(trade_date) AS newest_bar,
       date_diff('day', max(trade_date), CAST(ingest_date AS date)) AS lag_days, count(DISTINCT ticker) AS tickers
FROM stockmacro.prices GROUP BY ingest_date ORDER BY ingest_date;

-- Price correctness: rejected share per load
SELECT v.ingest_date, v.valid_rows, coalesce(r.rejected_rows, 0) AS rejected_rows,
       round(100.0 * coalesce(r.rejected_rows, 0) / (v.valid_rows + coalesce(r.rejected_rows, 0)), 3) AS rejected_pct
FROM (SELECT ingest_date, count(*) AS valid_rows FROM stockmacro.prices GROUP BY ingest_date) v
LEFT JOIN (SELECT ingest_date, count(*) AS rejected_rows FROM stockmacro.prices_rejects GROUP BY ingest_date) r
  ON r.ingest_date = v.ingest_date
ORDER BY v.ingest_date;

-- Example of the three-source view, Apple, last 8 quarters
SELECT ticker, period_end, net_margin_pct, fed_funds_rate, treasury_10y, close_quarter_end, price_change_qoq_pct
FROM stockmacro.company_quarter_market WHERE ticker = 'AAPL' ORDER BY period_end DESC LIMIT 8
