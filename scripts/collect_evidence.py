"""Collect all evidence for docs/07 and the deck in ONE run and print it as Markdown tables.
Usage (CloudShell, repo folder):  python3 scripts/collect_evidence.py <LAKE_BUCKET>
Runs read-only SELECTs in Athena workgroup stockmacro-wg and reads the run summaries from S3."""
import json
import sys
import time

import boto3

BUCKET = sys.argv[1]
REGION = "us-east-1"
athena = boto3.client("athena", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)


def query(sql):
    qid = athena.start_query_execution(QueryString=sql, WorkGroup="stockmacro-wg")["QueryExecutionId"]
    while True:
        st = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if st["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if st["State"] != "SUCCEEDED":
        return None, [st["State"] + ": " + st.get("StateChangeReason", "")]
    rows = []
    for page in athena.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        rows += [[c.get("VarCharValue", "NULL") for c in r["Data"]] for r in page["ResultSet"]["Rows"]]
    return rows[0], rows[1:]


def md(title, header, rows):
    print(f"\n### {title}\n")
    if header is None:
        print("QUERY FAILED:", rows[0])
        return
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for r in rows:
        print("| " + " | ".join(r) + " |")


QUERIES = [
    ("1. Rows per daily load (prices)",
     "SELECT ingest_date, count(*) AS valid_rows, count(DISTINCT ticker) AS tickers, "
     "min(trade_date) AS oldest_bar, max(trade_date) AS newest_bar "
     "FROM stockmacro.prices GROUP BY ingest_date ORDER BY ingest_date"),
    ("2. Price coverage KPI",
     "SELECT count(DISTINCT ticker) AS tickers_with_latest_bar, "
     "(SELECT max(trade_date) FROM stockmacro.prices_latest) AS latest_trade_date "
     "FROM stockmacro.prices_latest WHERE trade_date = (SELECT max(trade_date) FROM stockmacro.prices_latest)"),
    ("3. Price freshness KPI",
     "SELECT ingest_date, max(trade_date) AS newest_bar, "
     "date_diff('day', max(trade_date), CAST(ingest_date AS date)) AS lag_days, count(DISTINCT ticker) AS tickers "
     "FROM stockmacro.prices GROUP BY ingest_date ORDER BY ingest_date"),
    ("4. Price correctness KPI",
     "SELECT v.ingest_date, v.valid_rows, coalesce(r.rejected_rows, 0) AS rejected_rows, "
     "round(100.0 * coalesce(r.rejected_rows, 0) / (v.valid_rows + coalesce(r.rejected_rows, 0)), 3) AS rejected_pct "
     "FROM (SELECT ingest_date, count(*) AS valid_rows FROM stockmacro.prices GROUP BY ingest_date) v "
     "LEFT JOIN (SELECT ingest_date, count(*) AS rejected_rows FROM stockmacro.prices_rejects GROUP BY ingest_date) r "
     "ON r.ingest_date = v.ingest_date ORDER BY v.ingest_date"),
    ("5. Three-source view: Apple, last 8 quarters",
     "SELECT ticker, period_end, net_margin_pct, fed_funds_rate, treasury_10y, close_quarter_end, price_change_qoq_pct "
     "FROM stockmacro.company_quarter_market WHERE ticker = 'AAPL' ORDER BY period_end DESC LIMIT 8"),
    ("6. Three-source view: how many company-quarters got a price",
     "SELECT count(*) AS company_quarters, count(close_quarter_end) AS with_price, "
     "count(DISTINCT ticker) AS tickers FROM stockmacro.company_quarter_market"),
    ("7. Latest quarter, five companies (one row each)",
     "SELECT ticker, period_end, revenue, net_margin_pct, fed_funds_rate, treasury_10y, close_quarter_end, trading_days "
     "FROM (SELECT *, row_number() OVER (PARTITION BY ticker ORDER BY period_end DESC) AS rn "
     "FROM stockmacro.company_quarter_market WHERE ticker IN ('AAPL','MSFT','NVDA','JPM','XOM')) WHERE rn = 1 ORDER BY ticker"),
]

for title, sql in QUERIES:
    header, rows = query(sql)
    md(title, header, rows)

# Run summaries written by the three Lambdas (trigger = schedule / manual / backfill)
print("\n### 8. Run summaries from S3 (logs/runs/*/summary.json)\n")
print("| source | ingest_date | trigger | range | succeeded/requested | valid_rows | rejected_rows |")
print("|---|---|---|---|---|---|---|")
for src in ("edgar", "fred", "yahoo"):
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=f"logs/runs/{src}/")
    for page in pages:
        for o in page.get("Contents", []):
            if not o["Key"].endswith("summary.json"):
                continue
            s = json.loads(s3.get_object(Bucket=BUCKET, Key=o["Key"])["Body"].read())
            ok = s.get("succeeded", "?")
            req = s.get("requested", s.get("series_requested", "?"))
            print(f"| {src} | {s.get('ingest_date')} | {s.get('trigger', 'n/a (before field existed)')} | "
                  f"{s.get('range', '-')} | {ok}/{req} | {s.get('valid_rows', s.get('rows', '-'))} | {s.get('rejected_rows', '-')} |")
