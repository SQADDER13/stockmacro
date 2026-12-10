"""End-to-end test of both Lambdas with a fake S3 and fake APIs (no AWS, no network)."""
import importlib
import json
import os
import pathlib
import sys
import types

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, **kw):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        data = self.objects[Key]
        return {"Body": types.SimpleNamespace(read=lambda: data)}


def load(module, s3):
    fake = types.ModuleType("boto3")
    fake.client = lambda name: s3 if name == "s3" else types.SimpleNamespace(
        get_secret_value=lambda SecretId: {"SecretString": "k" * 32})
    sys.modules["boto3"] = fake
    os.environ.update(LAKE_BUCKET="b", SEC_USER_AGENT="Test t@example.com", FRED_SECRET_NAME="s",
                      REQUEST_SLEEP_S="0")
    sys.modules.pop(module, None)
    return importlib.import_module(module)


def test_edgar_and_fred_handlers_write_raw_and_curated():
    s3 = FakeS3()
    s3.objects["config/watchlist.csv"] = b"ticker,cik,name\nAAPL,320193,Apple\n"
    s3.objects["config/tag_mapping.csv"] = (ROOT / "config/tag_mapping.csv").read_bytes()

    edgar = load("ingest_edgar", s3)
    facts = {"cik": 320193, "facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [
            {"val": 5, "start": "2026-01-01", "end": "2026-03-31", "accn": "a", "fy": 2026, "fp": "Q1", "form": "10-Q", "filed": "2026-04-30"}]}},
        "Assets": {"units": {"USD": [
            {"val": -1, "end": "2026-03-31", "accn": "b", "fy": 2026, "fp": "Q1", "form": "10-Q", "filed": "2026-04-30"}]}}}}}
    edgar.fetch = lambda url: json.dumps(facts).encode()
    summary = edgar.handler({"ingest_date": "2026-12-03"}, None)
    assert (summary["valid_rows"], summary["rejected_rows"]) == (1, 1)
    assert summary["trigger"] == "backfill"                     # ingest_date given by hand and not today
    assert "raw/edgar/companyfacts/cik=0000320193/ingest_date=2026-12-03/companyfacts.json" in s3.objects
    good = json.loads(s3.objects["curated/fundamentals/ingest_date=2026-12-03/data.jsonl"].splitlines()[0])
    bad = json.loads(s3.objects["curated/fundamentals_rejects/ingest_date=2026-12-03/data.jsonl"].splitlines()[0])
    assert good["metric"] == "net_income" and bad["reject_reason"] == "negative_assets"

    assert edgar.handler({"source": "aws.events"}, None)["trigger"] == "schedule"
    before = dict(s3.objects)
    edgar.handler({"ingest_date": "2026-12-03"}, None)          # re-run same day
    assert s3.objects.keys() == before.keys()                   # idempotent: same keys, no duplicates

    fred = load("ingest_fred", s3)
    urls = []
    fred.fetch = lambda url: urls.append(url) or json.dumps({"observations": [
        {"date": "2026-11-01", "value": "4.1"}, {"date": "2026-11-02", "value": "."}]}).encode()
    summary = fred.handler({"ingest_date": "2026-12-03"}, None)
    assert all("realtime_start=2026-12-03" in u for u in urls)   # backfill asks FRED for that day's vintage
    assert summary["rows"] == len(fred.SERIES)                                  # 1 valid row per series, '.' dropped
    macro = [json.loads(l) for l in s3.objects["curated/macro/ingest_date=2026-12-03/data.jsonl"].splitlines()]
    assert {m["series_id"] for m in macro} == set(fred.SERIES) and all(m["value"] == 4.1 for m in macro)
