"""Fetch SEC EDGAR XBRL 'companyfacts' for every company in the watchlist and
store the response UNCHANGED in the raw zone of the data lake.

Idempotent: the S3 key contains the ingest date, so a re-run on the same day
overwrites the same objects instead of creating duplicates.
"""
import csv
import datetime as dt
import io
import json
import os
import time
import urllib.error
import urllib.request

import boto3

s3 = boto3.client("s3")

BUCKET = os.environ["LAKE_BUCKET"]
USER_AGENT = os.environ["SEC_USER_AGENT"]            # e.g. "Name name@email.com" (SEC requires contact info)
SLEEP_S = float(os.environ.get("REQUEST_SLEEP_S", "0.2"))   # ~5 req/s, SEC limit is 10 req/s
MAX_FAIL_RATIO = float(os.environ.get("MAX_FAIL_RATIO", "0.2"))
URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
RETRY_STATUS = {429, 500, 502, 503, 504}


def fetch(url, retries=4):
    """GET with exponential backoff on throttling / server errors."""
    for attempt in range(retries):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code in RETRY_STATUS and attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise
        except urllib.error.URLError:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
                continue
            raise


def load_watchlist():
    body = s3.get_object(Bucket=BUCKET, Key="config/watchlist.csv")["Body"].read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(body)))


def handler(event, context):
    ingest_date = (event or {}).get("ingest_date") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    watchlist = load_watchlist()
    ok, failed = [], []

    for row in watchlist:
        cik = int(row["cik"])
        key = f"raw/edgar/companyfacts/cik={cik:010d}/ingest_date={ingest_date}/companyfacts.json"
        try:
            body = fetch(URL.format(cik=cik))
            json.loads(body)  # sanity check only; the stored object stays byte-identical
            s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/json")
            ok.append(row["ticker"])
        except Exception as e:  # keep going, decide at the end
            failed.append({"ticker": row["ticker"], "error": f"{type(e).__name__}: {e}"})
        time.sleep(SLEEP_S)

    summary = {"source": "edgar", "ingest_date": ingest_date, "requested": len(watchlist),
               "succeeded": len(ok), "failed": failed}
    print(json.dumps(summary))  # structured log line -> CloudWatch Logs
    s3.put_object(Bucket=BUCKET, Key=f"logs/runs/edgar/ingest_date={ingest_date}/summary.json",
                  Body=json.dumps(summary).encode(), ContentType="application/json")

    if len(failed) / max(len(watchlist), 1) > MAX_FAIL_RATIO:
        raise RuntimeError(f"EDGAR ingest failed for {len(failed)}/{len(watchlist)} companies")
    return summary
