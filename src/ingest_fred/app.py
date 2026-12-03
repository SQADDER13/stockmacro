"""Fetch FRED observations for the configured series and store them unchanged
in the raw zone. The API key is read from AWS Secrets Manager and never logged."""
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

import boto3

s3 = boto3.client("s3")
secrets = boto3.client("secretsmanager")

BUCKET = os.environ["LAKE_BUCKET"]
SECRET_NAME = os.environ["FRED_SECRET_NAME"]
SERIES = [s.strip() for s in os.environ.get("FRED_SERIES", "FEDFUNDS,CPIAUCSL,UNRATE,GDPC1,DGS10").split(",")]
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
    ingest_date = (event or {}).get("ingest_date") or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    api_key = secrets.get_secret_value(SecretId=SECRET_NAME)["SecretString"].strip()
    ok, failed = [], []

    for sid in SERIES:
        qs = urllib.parse.urlencode({"series_id": sid, "api_key": api_key, "file_type": "json",
                                     "observation_start": OBS_START})
        try:
            body = fetch(f"{BASE}?{qs}")
            json.loads(body)
            s3.put_object(Bucket=BUCKET,
                          Key=f"raw/fred/series_id={sid}/ingest_date={ingest_date}/observations.json",
                          Body=body, ContentType="application/json")
            ok.append(sid)
        except Exception as e:  # never include the URL: it contains the API key
            failed.append({"series_id": sid, "error": type(e).__name__})

    summary = {"source": "fred", "ingest_date": ingest_date, "requested": len(SERIES),
               "succeeded": len(ok), "failed": failed}
    print(json.dumps(summary))
    s3.put_object(Bucket=BUCKET, Key=f"logs/runs/fred/ingest_date={ingest_date}/summary.json",
                  Body=json.dumps(summary).encode(), ContentType="application/json")
    if failed:  # only 5 series, every one matters for the macro join
        raise RuntimeError(f"FRED ingest failed for {[f['series_id'] for f in failed]}")
    return summary
