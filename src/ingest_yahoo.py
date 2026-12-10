"""Fetch daily prices (Yahoo Finance chart endpoint, the one the yfinance library wraps) for
the watchlist, store the response unchanged in the raw zone, then validate it and write the
curated zone as JSON Lines. Unofficial source: no key, can be rate limited or blocked."""
import csv
import datetime as dt
import io
import json
import os
import time
import urllib.error
import urllib.request

import boto3

from transform import run_trigger, flatten_yahoo, to_jsonl

s3 = boto3.client("s3")

BUCKET = os.environ["LAKE_BUCKET"]
RANGE = os.environ.get("YAHOO_RANGE", "1mo")            # daily load; one-off history load: event {"range": "5y"}
SLEEP_S = float(os.environ.get("REQUEST_SLEEP_S", "0.5"))   # ~2 req/s, unofficial source: be gentle
MAX_FAIL_RATIO = float(os.environ.get("MAX_FAIL_RATIO", "0.1"))   # a few delisted symbols are tolerated
BASE = "https://query1.finance.yahoo.com/v8/finance/chart/"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) stockmacro-course-project"
RETRY_STATUS = {429, 500, 502, 503, 504}


def fetch(url, retries=4):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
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


def handler(event, context):
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    ingest_date = (event or {}).get("ingest_date") or today
    trigger = run_trigger(event, ingest_date, today)
    rng = (event or {}).get("range") or RANGE
    watch = s3.get_object(Bucket=BUCKET, Key="config/watchlist.csv")["Body"].read().decode("utf-8")
    tickers = [row["ticker"].strip() for row in csv.DictReader(io.StringIO(watch))]

    ok, failed, valid, rejected = [], [], [], []
    for t in tickers:
        symbol = t.replace(".", "-")                    # Yahoo writes BRK-B, the watchlist may write BRK.B
        try:
            body = fetch(f"{BASE}{symbol}?range={rng}&interval=1d")
            good, bad = flatten_yahoo(body, t, ingest_date)
            s3.put_object(Bucket=BUCKET, Key=f"raw/yahoo/chart/ticker={t}/ingest_date={ingest_date}/chart.json",
                          Body=body, ContentType="application/json")
            valid.extend(good)
            rejected.extend(bad)
            ok.append(t)
        except Exception as e:
            failed.append({"ticker": t, "error": f"{type(e).__name__}: {e}"})
        time.sleep(SLEEP_S)

    if ok:   # never overwrite a good partition with an empty one when every call failed
        for table, rows, drop in (("prices", valid, ("ingest_date", "reject_reason")),
                                  ("prices_rejects", rejected, ("ingest_date",))):   # rejects keep their reason
            s3.put_object(Bucket=BUCKET, Key=f"curated/{table}/ingest_date={ingest_date}/data.jsonl",
                          Body=to_jsonl(rows, drop).encode("utf-8"), ContentType="application/x-ndjson")

    summary = {"source": "yahoo", "ingest_date": ingest_date, "trigger": trigger, "range": rng,
               "requested": len(tickers), "succeeded": len(ok), "failed": failed,
               "valid_rows": len(valid), "rejected_rows": len(rejected)}
    print(json.dumps(summary))
    s3.put_object(Bucket=BUCKET, Key=f"logs/runs/yahoo/ingest_date={ingest_date}/summary.json",
                  Body=json.dumps(summary).encode(), ContentType="application/json")
    if not ok or len(failed) / max(len(tickers), 1) > MAX_FAIL_RATIO:
        raise RuntimeError(f"Yahoo ingest failed for {[f['ticker'] for f in failed]}")
    return summary
