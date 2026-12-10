import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from transform import flatten_companyfacts, flatten_fred, load_tag_mapping, to_jsonl  # noqa: E402

TAGS = load_tag_mapping((pathlib.Path(__file__).resolve().parents[1] / "config/tag_mapping.csv").read_text())
TODAY = dt.date(2026, 12, 3)


def fact(val, start, end, filed, form="10-Q", accn="0000000000-26-000001"):
    d = {"val": val, "end": end, "accn": accn, "fy": 2026, "fp": "Q1", "form": form, "filed": filed}
    if start:
        d["start"] = start
    return d


def doc(**tags):
    return json.dumps({"cik": 320193, "facts": {"us-gaap": {
        t: {"units": {u: f for u, f in units.items()}} for t, units in tags.items()}}})


def run(raw):
    return flatten_companyfacts(raw, {320193: "AAPL"}, TAGS, "2026-12-03", today=TODAY)


def test_valid_quarterly_revenue():
    rows = run(doc(Revenues={"USD": [fact(1000, "2026-01-01", "2026-03-31", "2026-04-30")]}))
    assert len(rows) == 1
    r = rows[0]
    assert (r["ticker"], r["metric"], r["period_days"], r["reject_reason"]) == ("AAPL", "revenue", 89, None)


def test_restatement_keeps_latest_filing():
    rows = run(doc(Revenues={"USD": [
        fact(1000, "2026-01-01", "2026-03-31", "2026-04-30"),
        fact(1100, "2026-01-01", "2026-03-31", "2026-07-30")]}))
    assert [r["value"] for r in rows] == [1100]


def test_tag_priority_beats_legacy_tag():
    rows = run(doc(
        Revenues={"USD": [fact(1, "2026-01-01", "2026-03-31", "2026-04-30")]},
        RevenueFromContractWithCustomerExcludingAssessedTax={"USD": [fact(2, "2026-01-01", "2026-03-31", "2026-04-30")]}))
    assert len(rows) == 1 and rows[0]["value"] == 2


def test_wrong_unit_rejected():
    rows = run(doc(NetIncomeLoss={"EUR": [fact(5, "2026-01-01", "2026-03-31", "2026-04-30")]}))
    assert rows[0]["reject_reason"] == "unexpected_unit"


def test_future_period_and_negative_assets_rejected():
    rows = run(doc(Assets={"USD": [fact(-5, None, "2026-03-31", "2026-04-30"),
                                    fact(5, None, "2027-03-31", "2026-04-30", accn="x")]}))
    assert sorted(r["reject_reason"] for r in rows) == ["future_period", "negative_assets"]


def test_other_forms_and_old_periods_skipped():
    rows = run(doc(NetIncomeLoss={"USD": [
        fact(1, "2026-01-01", "2026-03-31", "2026-04-30", form="8-K"),
        fact(1, "2015-01-01", "2015-03-31", "2015-04-30")]}))
    assert rows == []


def test_as_of_drops_facts_filed_later():
    raw = doc(NetIncomeLoss={"USD": [fact(1, "2026-01-01", "2026-03-31", "2026-04-30"),
                                     fact(2, "2026-04-01", "2026-06-30", "2026-07-30", accn="y")]})
    rows = flatten_companyfacts(raw, {320193: "AAPL"}, TAGS, "2026-05-01", today=dt.date(2026, 5, 1), as_of="2026-05-01")
    assert [r["value"] for r in rows] == [1]          # the July filing did not exist yet on 1 May


def test_fred_drops_missing_dots():
    raw = json.dumps({"observations": [{"date": "2026-11-27", "value": "."}, {"date": "2026-11-28", "value": "4.05"}]})
    rows = flatten_fred(raw, "DGS10", "2026-12-03")
    assert rows == [{"series_id": "DGS10", "obs_date": "2026-11-28", "value": 4.05, "ingest_date": "2026-12-03"}]


def test_to_jsonl_drops_partition_and_reject_columns():
    rows = run(doc(NetIncomeLoss={"USD": [fact(5, "2026-01-01", "2026-03-31", "2026-04-30")]}))
    line = json.loads(to_jsonl(rows).splitlines()[0])
    assert "ingest_date" not in line and "reject_reason" not in line and line["metric"] == "net_income"
