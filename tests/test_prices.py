"""Tests for the Yahoo Finance source with a fake S3 and fake responses (no AWS, no network)."""
import importlib
import json
import os
import pathlib
import sys
import types

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from transform import flatten_yahoo as parse_chart  # noqa: E402

DAY = 86400
T0 = 1765324800  # 2025-12-10 00:00:00 UTC; gmtoffset 0 keeps the dates easy to read


def chart(closes, highs=None, lows=None, volumes=None):
    n = len(closes)
    return json.dumps({"chart": {"error": None, "result": [{
        "meta": {"currency": "USD", "gmtoffset": 0},
        "timestamp": [T0 + i * DAY for i in range(n)],
        "indicators": {"quote": [{"open": closes, "high": highs or closes, "low": lows or closes,
                                  "close": closes, "volume": volumes or [100] * n}],
                       "adjclose": [{"adjclose": closes}]}}]}}).encode()


def test_parse_keeps_only_complete_days_before_ingest_date():
    valid, rejected = parse_chart(chart([10, 11, 12, 13]), "AAPL", "2025-12-12")
    assert [r["trade_date"] for r in valid] == ["2025-12-10", "2025-12-11"]   # 12-12 and 12-13 dropped
    assert rejected == [] and valid[0]["close"] == 10.0 and valid[0]["ingest_date"] == "2025-12-12"


def test_parse_rejects_bad_rows_with_reason():
    body = chart([10, None, -1, 5], highs=[10, 10, 10, 4], lows=[10, 10, 10, 6])
    valid, rejected = parse_chart(body, "AAPL", "2026-01-01")
    assert [r["reject_reason"] for r in rejected] == ["missing_close", "non_positive_price", "high_below_low"]
    assert len(valid) == 1


def test_parse_raises_on_yahoo_error_or_empty_result():
    with pytest.raises(ValueError):
        parse_chart(json.dumps({"chart": {"error": {"code": "Not Found"}, "result": None}}), "X", "2026-01-01")
    with pytest.raises(ValueError):
        parse_chart(json.dumps({"chart": {"error": None, "result": []}}), "X", "2026-01-01")


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kw):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        data = self.objects[Key]
        return {"Body": types.SimpleNamespace(read=lambda: data)}


def load(s3):
    fake = types.ModuleType("boto3")
    fake.client = lambda name: s3
    sys.modules["boto3"] = fake
    os.environ.update(LAKE_BUCKET="b", REQUEST_SLEEP_S="0")
    sys.modules.pop("ingest_yahoo", None)
    return importlib.import_module("ingest_yahoo")


def test_handler_writes_raw_and_curated_idempotently_and_labels_trigger():
    s3 = FakeS3()
    s3.objects["config/watchlist.csv"] = b"ticker,cik,name\nAAPL,320193,Apple\nBRK.B,1067983,Berkshire\n"
    y = load(s3)
    urls = []
    y.fetch = lambda url: (urls.append(url), chart([10, 11, 12]))[1]
    summary = y.handler({"ingest_date": "2025-12-12"}, None)
    assert summary["trigger"] == "backfill" and summary["succeeded"] == 2 and summary["valid_rows"] == 4
    assert urls[1].startswith(y.BASE + "BRK-B?")                          # dot mapped to dash for Yahoo
    assert "raw/yahoo/chart/ticker=BRK.B/ingest_date=2025-12-12/chart.json" in s3.objects
    first = json.loads(s3.objects["curated/prices/ingest_date=2025-12-12/data.jsonl"].splitlines()[0])
    assert first["ticker"] == "AAPL" and first["close"] == 10.0
    before = set(s3.objects)
    y.handler({"ingest_date": "2025-12-12"}, None)                         # re-run, same day
    assert set(s3.objects) == before                                       # same keys: no duplicates
    assert y.handler({"source": "aws.events", "ingest_date": "2025-12-12"}, None)["trigger"] == "schedule"


def test_handler_tolerates_one_failure_in_ten_but_not_more_and_never_wipes_a_partition():
    s3 = FakeS3()
    s3.objects["config/watchlist.csv"] = b"ticker,cik,name\n" + b"".join(b"T%d,1,x\n" % i for i in range(10))
    y = load(s3)

    def fetch_one_bad(url):
        if "/T3?" in url:
            raise RuntimeError("blocked")
        return chart([10, 11])
    y.fetch = fetch_one_bad
    assert y.handler({"ingest_date": "2025-12-12"}, None)["failed"][0]["ticker"] == "T3"   # 1 of 10: tolerated

    good = s3.objects["curated/prices/ingest_date=2025-12-12/data.jsonl"]
    y.fetch = lambda url: (_ for _ in ()).throw(RuntimeError("blocked"))
    with pytest.raises(RuntimeError):
        y.handler({"ingest_date": "2025-12-12"}, None)                    # all fail: run fails ...
    assert s3.objects["curated/prices/ingest_date=2025-12-12/data.jsonl"] == good   # ... data untouched


def test_rejects_keep_their_reason_and_valid_rows_do_not_have_one():
    s3 = FakeS3()
    s3.objects["config/watchlist.csv"] = b"ticker,cik,name\nAAPL,320193,Apple\n"
    y = load(s3)
    y.fetch = lambda url: chart([10, -1])
    y.handler({"ingest_date": "2025-12-12"}, None)
    good = json.loads(s3.objects["curated/prices/ingest_date=2025-12-12/data.jsonl"].splitlines()[0])
    bad = json.loads(s3.objects["curated/prices_rejects/ingest_date=2025-12-12/data.jsonl"].splitlines()[0])
    assert "reject_reason" not in good and "ingest_date" not in good
    assert bad["reject_reason"] == "non_positive_price"


def test_two_failures_in_ten_fail_the_run():
    s3 = FakeS3()
    s3.objects["config/watchlist.csv"] = b"ticker,cik,name\n" + b"".join(b"T%d,1,x\n" % i for i in range(10))
    y = load(s3)

    def two_bad(url):
        if "/T3?" in url or "/T4?" in url:
            raise RuntimeError("blocked")
        return chart([10, 11])
    y.fetch = two_bad
    with pytest.raises(RuntimeError):
        y.handler({"ingest_date": "2025-12-12"}, None)
