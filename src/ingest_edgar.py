"""Fetch SEC EDGAR XBRL 'companyfacts' for every company in the watchlist,
store the response UNCHANGED in the raw zone, then clean + validate it and write
the curated zone (valid rows, rejected rows) as JSON Lines.

Idempotent: all S3 keys contain the ingest date, so a re-run on the same day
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

from transform import run_trigger, flatten_companyfacts, load_tag_mapping, to_jsonl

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


def load_tag_map():
    body = s3.get_object(Bucket=BUCKET, Key="config/tag_mapping.csv")["Body"].read().decode("utf-8")
    return load_tag_mapping(body)


def handler(event, context):
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    ingest_date = (event or {}).get("ingest_date") or today
    backfill = run_trigger(event, ingest_date, today) == "backfill"   # point-in-time replay of a past day
    watchlist = load_watchlist()
    tag_map = load_tag_map()
    ticker_by_cik = {int(r["cik"]): r["ticker"] for r in watchlist}
    ok, failed = [], []
    valid, rejects = [], []

    for row in watchlist:
        cik = int(row["cik"])
        key = f"raw/edgar/companyfacts/cik={cik:010d}/ingest_date={ingest_date}/companyfacts.json"
        try:
            body = fetch(URL.format(cik=cik))
            json.loads(body)  # sanity check only; the stored object stays byte-identical
            s3.put_object(Bucket=BUCKET, Key=key, Body=body, ContentType="application/json")
            rows = flatten_companyfacts(body.decode("utf-8"), ticker_by_cik, tag_map, ingest_date,
                                        today=dt.date.fromisoformat(ingest_date) if backfill else None,
                                        as_of=ingest_date if backfill else None)
            for r in rows:
                (rejects if r["reject_reason"] else valid).append(r)
            ok.append(row["ticker"])
        except Exception as e:  # keep going, decide at the end
            failed.append({"ticker": row["ticker"], "error": f"{type(e).__name__}: {e}"})
        time.sleep(SLEEP_S)

    # curated zone: one file per ingest_date (same key on re-run = overwrite = idempotent)
    for table, rows, drop in (("fundamentals", valid, ("ingest_date", "reject_reason")),
                              ("fundamentals_rejects", rejects, ("ingest_date",))):   # rejects keep their reason
        s3.put_object(Bucket=BUCKET, Key=f"curated/{table}/ingest_date={ingest_date}/data.jsonl",
                      Body=to_jsonl(rows, drop).encode("utf-8"), ContentType="application/x-ndjson")

    summary = {"source": "edgar", "ingest_date": ingest_date, "trigger": run_trigger(event, ingest_date, today), "requested": len(watchlist),
               "succeeded": len(ok), "failed": failed, "valid_rows": len(valid), "rejected_rows": len(rejects)}
    print(json.dumps(summary))  # structured log line -> CloudWatch Logs
    s3.put_object(Bucket=BUCKET, Key=f"logs/runs/edgar/ingest_date={ingest_date}/summary.json",
                  Body=json.dumps(summary).encode(), ContentType="application/json")

    if len(failed) / max(len(watchlist), 1) > MAX_FAIL_RATIO:
        raise RuntimeError(f"EDGAR ingest failed for {len(failed)}/{len(watchlist)} companies")
    return summary
