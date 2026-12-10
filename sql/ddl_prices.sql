-- Yahoo Finance daily prices (curated zone, JSON Lines, partition projection: no crawler).
-- Replace <BUCKET> with the LakeBucketName stack output: python3 scripts/run_sql.py sql/ddl_prices.sql <BUCKET>
CREATE EXTERNAL TABLE IF NOT EXISTS stockmacro.prices (
  ticker string, trade_date date, `open` double, high double, low double, `close` double,
  adj_close double, volume bigint, currency string)
PARTITIONED BY (ingest_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
STORED AS TEXTFILE
LOCATION 's3://<BUCKET>/curated/prices/'
TBLPROPERTIES (
  'projection.enabled'='true',
  'projection.ingest_date.type'='date',
  'projection.ingest_date.format'='yyyy-MM-dd',
  'projection.ingest_date.range'='2026-12-01,NOW',
  'storage.location.template'='s3://<BUCKET>/curated/prices/ingest_date=${ingest_date}/');

CREATE EXTERNAL TABLE IF NOT EXISTS stockmacro.prices_rejects (
  ticker string, trade_date date, `open` double, high double, low double, `close` double,
  adj_close double, volume bigint, currency string, reject_reason string)
PARTITIONED BY (ingest_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
STORED AS TEXTFILE
LOCATION 's3://<BUCKET>/curated/prices_rejects/'
TBLPROPERTIES (
  'projection.enabled'='true',
  'projection.ingest_date.type'='date',
  'projection.ingest_date.format'='yyyy-MM-dd',
  'projection.ingest_date.range'='2026-12-01,NOW',
  'storage.location.template'='s3://<BUCKET>/curated/prices_rejects/ingest_date=${ingest_date}/')
