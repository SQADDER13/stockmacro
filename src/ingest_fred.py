"""Fetch FRED observations for the configured series, store them unchanged in the
raw zone, then clean them and write the curated zone as JSON Lines. The API key is
read from AWS Secrets Manager and never logged."""
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import boto3

from transform import run_trigger, flatten_fred, to_jsonl

s3 = boto3.client("s3")
secrets = boto3.client("secretsmanager")

BUCKET = os.environ["LAKE_BUCKET"]
SECRET_NAME = os.environ["FRED_SECRET_NAME"]
SERIES = [s.strip() for s in os.environ.get("FRED_SERIES", "FEDFUNDS,CPIAUCSL,UNRATE,GDPC1,DGS10,DGS2,T10Y2Y").split(",")]
OBS_START = os.environ.get("OBSERVATION_START", "2019-01-01")
BASE = "https://api.stlouisfed.org/fred/series/observations"
RETRY_STATUS = {429, 500, 502, 503, 504}


def fetch(url, retries=4):
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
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
    backfill = run_trigger(event, ingest_date, today) == "backfill"   # point-in-time replay of a past day
    api_key = secrets.get_secret_value(SecretId=SECRET_NAME)["SecretString"].strip()
    ok, failed = [], []
    macro = []

    for sid in SERIES:
        params = {"series_id": sid, "api_key": api_key, "file_type": "json", "observation_start": OBS_START}
        if backfill:  # FRED vintage data: the series as it was published on that day
            params.update(realtime_start=ingest_date, realtime_end=ingest_date)
        qs = urllib.parse.urlencode(params)
        try:
            body = fetch(f"{BASE}?{qs}")
            json.loads(body)
            s3.put_object(Bucket=BUCKET,
                          Key=f"raw/fred/series_id={sid}/ingest_date={ingest_date}/observations.json",
                          Body=body, ContentType="application/json")
            macro.extend(flatten_fred(body.decode("utf-8"), sid, ingest_date))
            ok.append(sid)
        except Exception as e:  # never include the URL: it contains the API key
            failed.append({"series_id": sid, "error": type(e).__name__})

    s3.put_object(Bucket=BUCKET, Key=f"curated/macro/ingest_date={ingest_date}/data.jsonl",
                  Body=to_jsonl(macro).encode("utf-8"), ContentType="application/x-ndjson")

    summary = {"source": "fred", "ingest_date": ingest_date, "trigger": run_trigger(event, ingest_date, today), "requested": len(SERIES),
               "succeeded": len(ok), "failed": failed, "rows": len(macro)}
    print(json.dumps(summary))
    s3.put_object(Bucket=BUCKET, Key=f"logs/runs/fred/ingest_date={ingest_date}/summary.json",
                  Body=json.dumps(summary).encode(), ContentType="application/json")
    if failed:  # only 7 series, every one matters for the macro join
        raise RuntimeError(f"FRED ingest failed for {[f['series_id'] for f in failed]}")
    return summary
