-- Replace <BUCKET> with the LakeBucketName stack output. Run once in Athena (workgroup stockmacro-wg).
-- Athena runs ONE statement per execution: run them one by one (or see README for a script).
-- The curated zone is JSON Lines written by the two Lambdas. Tables live in the AWS Glue Data Catalog.
-- Partition projection => new daily partitions appear automatically, no MSCK REPAIR needed.
CREATE DATABASE IF NOT EXISTS stockmacro;

CREATE EXTERNAL TABLE IF NOT EXISTS stockmacro.fundamentals (
  ticker string, cik bigint, metric string, tag_used string,
  period_start date, period_end date, period_days int, value double, unit string,
  form string, fy int, fp string, filed date, accession string
)
PARTITIONED BY (ingest_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
STORED AS TEXTFILE
LOCATION 's3://<BUCKET>/curated/fundamentals/'
TBLPROPERTIES ('projection.enabled'='true', 'projection.ingest_date.type'='date',
  'projection.ingest_date.format'='yyyy-MM-dd', 'projection.ingest_date.range'='2026-12-01,NOW',
  'storage.location.template'='s3://<BUCKET>/curated/fundamentals/ingest_date=${ingest_date}/');

CREATE EXTERNAL TABLE IF NOT EXISTS stockmacro.fundamentals_rejects (
  ticker string, cik bigint, metric string, tag_used string,
  period_start date, period_end date, period_days int, value double, unit string,
  form string, fy int, fp string, filed date, accession string, reject_reason string
)
PARTITIONED BY (ingest_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
STORED AS TEXTFILE
LOCATION 's3://<BUCKET>/curated/fundamentals_rejects/'
TBLPROPERTIES ('projection.enabled'='true', 'projection.ingest_date.type'='date',
  'projection.ingest_date.format'='yyyy-MM-dd', 'projection.ingest_date.range'='2026-12-01,NOW',
  'storage.location.template'='s3://<BUCKET>/curated/fundamentals_rejects/ingest_date=${ingest_date}/');

-- `macro` is a reserved word in Athena DDL, hence the backticks
CREATE EXTERNAL TABLE IF NOT EXISTS stockmacro.`macro` (
  series_id string, obs_date date, value double
)
PARTITIONED BY (ingest_date string)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
STORED AS TEXTFILE
LOCATION 's3://<BUCKET>/curated/macro/'
TBLPROPERTIES ('projection.enabled'='true', 'projection.ingest_date.type'='date',
  'projection.ingest_date.format'='yyyy-MM-dd', 'projection.ingest_date.range'='2026-12-01,NOW',
  'storage.location.template'='s3://<BUCKET>/curated/macro/ingest_date=${ingest_date}/');
