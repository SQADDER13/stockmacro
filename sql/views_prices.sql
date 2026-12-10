-- 1) Latest version of every daily bar (daily loads overlap by about a month, the newest load wins)
CREATE OR REPLACE VIEW stockmacro.prices_latest AS
SELECT ticker, trade_date, "open", high, low, "close", adj_close, volume, currency, ingest_date
FROM (
  SELECT p.*, row_number() OVER (PARTITION BY ticker, trade_date ORDER BY ingest_date DESC) AS rn
  FROM stockmacro.prices p)
WHERE rn = 1;

-- 2) Calendar-quarter grain: last close of the quarter, average close, trading days seen
CREATE OR REPLACE VIEW stockmacro.prices_quarterly AS
SELECT ticker, date_trunc('quarter', trade_date) AS quarter_start,
       max(trade_date) AS last_trade_date,
       max_by("close", trade_date) AS close_quarter_end,
       max_by(adj_close, trade_date) AS adj_close_quarter_end,
       avg("close") AS avg_close, sum(volume) AS volume_sum, count(*) AS trading_days
FROM stockmacro.prices_latest
GROUP BY 1, 2;

-- 3) THREE-SOURCE INTEGRATION (EDGAR x FRED x Yahoo): company_quarter_macro plus market data.
-- trading_days < about 60 means the quarter is still running (or the history load starts mid-quarter).
CREATE OR REPLACE VIEW stockmacro.company_quarter_market AS
SELECT c.*, p.close_quarter_end, p.avg_close, p.trading_days,
       round(100.0 * (p.close_quarter_end /
             lag(p.close_quarter_end) OVER (PARTITION BY c.ticker ORDER BY c.period_end) - 1), 2) AS price_change_qoq_pct
FROM stockmacro.company_quarter_macro c
LEFT JOIN stockmacro.prices_quarterly p ON p.ticker = c.ticker AND p.quarter_start = c.quarter_start;
