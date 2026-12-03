"""AWS Glue (Spark) job: raw JSON for one ingest_date -> curated Parquet.
Writes three tables, each partitioned by ingest_date (dynamic partition
overwrite => re-running the same day is idempotent):
  curated/fundamentals/          valid, deduplicated facts
  curated/fundamentals_rejects/  invalid facts with reject_reason (for the correctness KPI)
  curated/macro/                 FRED observations
"""
import csv
import io
import sys

import boto3
from awsglue.utils import getResolvedOptions
from pyspark.sql import SparkSession, functions as F, types as T

from transform import flatten_companyfacts, flatten_fred, load_tag_mapping

args = getResolvedOptions(sys.argv, ["LAKE_BUCKET", "ingest_date"])
bucket, ingest_date = args["LAKE_BUCKET"], args["ingest_date"]

spark = (SparkSession.builder
         .config("spark.sql.sources.partitionOverwriteMode", "dynamic").getOrCreate())
sc = spark.sparkContext
s3 = boto3.client("s3")


def read_cfg(key):
    return s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")


tag_map = load_tag_mapping(read_cfg("config/tag_mapping.csv"))
ticker_by_cik = {int(r["cik"]): r["ticker"] for r in csv.DictReader(io.StringIO(read_cfg("config/watchlist.csv")))}
b_tags, b_tickers = sc.broadcast(tag_map), sc.broadcast(ticker_by_cik)

# ---------- EDGAR ----------
edgar_glob = f"s3://{bucket}/raw/edgar/companyfacts/*/ingest_date={ingest_date}/*.json"
rows = (sc.wholeTextFiles(edgar_glob)
          .flatMap(lambda kv: flatten_companyfacts(kv[1], b_tickers.value, b_tags.value, ingest_date)))

schema = T.StructType([
    T.StructField("ticker", T.StringType()), T.StructField("cik", T.LongType()),
    T.StructField("metric", T.StringType()), T.StructField("tag_used", T.StringType()),
    T.StructField("period_start", T.StringType()), T.StructField("period_end", T.StringType()),
    T.StructField("period_days", T.IntegerType()), T.StructField("value", T.DoubleType()),
    T.StructField("unit", T.StringType()), T.StructField("form", T.StringType()),
    T.StructField("fy", T.IntegerType()), T.StructField("fp", T.StringType()),
    T.StructField("filed", T.StringType()), T.StructField("accession", T.StringType()),
    T.StructField("ingest_date", T.StringType()), T.StructField("reject_reason", T.StringType()),
])
df = spark.createDataFrame(rows.map(lambda r: tuple(r.get(f.name) for f in schema.fields)), schema)
for c in ("period_start", "period_end", "filed"):
    df = df.withColumn(c, F.to_date(c))
df = df.cache()

valid = df.filter(F.col("reject_reason").isNull()).drop("reject_reason")
rejects = df.filter(F.col("reject_reason").isNotNull())
valid.write.mode("overwrite").partitionBy("ingest_date").parquet(f"s3://{bucket}/curated/fundamentals/")
rejects.write.mode("overwrite").partitionBy("ingest_date").parquet(f"s3://{bucket}/curated/fundamentals_rejects/")
print(f"fundamentals valid={valid.count()} rejected={rejects.count()}")

# ---------- FRED ----------
fred = (sc.wholeTextFiles(f"s3://{bucket}/raw/fred/series_id=*/ingest_date={ingest_date}/*.json")
          .flatMap(lambda kv: flatten_fred(
              kv[1], kv[0].split("series_id=")[1].split("/")[0], ingest_date)))
fschema = T.StructType([T.StructField("series_id", T.StringType()), T.StructField("obs_date", T.StringType()),
                        T.StructField("value", T.DoubleType()), T.StructField("ingest_date", T.StringType())])
fdf = (spark.createDataFrame(fred.map(lambda r: (r["series_id"], r["obs_date"], r["value"], r["ingest_date"])), fschema)
            .withColumn("obs_date", F.to_date("obs_date")))
fdf.write.mode("overwrite").partitionBy("ingest_date").parquet(f"s3://{bucket}/curated/macro/")
print(f"macro rows={fdf.count()}")
