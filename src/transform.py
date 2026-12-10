"""Pure-Python cleaning / validation logic (no AWS) so it can be unit-tested
locally. The two ingest Lambdas call these functions and write the result to
the curated zone as JSON Lines."""
import csv
import datetime as dt
import io
import json

MIN_PERIOD_END = "2020-01-01"          # keep the curated table small
ALLOWED_FORMS = {"10-Q", "10-K"}


def load_tag_mapping(csv_text):
    """-> {tag: {"metric", "priority", "unit", "kind"}}"""
    out = {}
    for r in csv.DictReader(io.StringIO(csv_text)):
        out[r["tag"]] = {"metric": r["metric"], "priority": int(r["priority"]),
                         "unit": r["unit"], "kind": r["kind"]}
    return out


def _d(s):
    return dt.date.fromisoformat(s) if s else None


def flatten_companyfacts(raw_text, ticker_by_cik, tag_map, ingest_date, today=None, as_of=None):
    """One raw companyfacts JSON -> list of row dicts.
    Every row has `reject_reason` = None (valid) or a short string (invalid).
    Duplicate facts (same metric+period, restated in later filings) are collapsed:
    lower tag priority wins, then the most recently filed value.
    `as_of` (YYYY-MM-DD, used for backfill) drops facts filed after that date, which rebuilds
    what the curated table would have contained on that day (EDGAR tags every fact with `filed`)."""
    today = today or dt.date.today()
    doc = json.loads(raw_text)
    cik = int(doc["cik"])
    ticker = ticker_by_cik.get(cik, str(cik))
    gaap = doc.get("facts", {}).get("us-gaap", {})
    candidates = {}   # (metric, start, end) -> (priority, filed, row)
    rejects = []

    for tag, spec in tag_map.items():
        if tag not in gaap:
            continue
        for unit, facts in gaap[tag].get("units", {}).items():
            for f in facts:
                if f.get("form") not in ALLOWED_FORMS:
                    continue
                if as_of and (f.get("filed") or "") > as_of:
                    continue
                if f.get("end", "") < MIN_PERIOD_END:
                    continue
                start, end = _d(f.get("start")), _d(f.get("end"))
                row = {
                    "ticker": ticker, "cik": cik, "metric": spec["metric"], "tag_used": tag,
                    "period_start": start.isoformat() if start else None,
                    "period_end": end.isoformat() if end else None,
                    "period_days": (end - start).days if start and end else None,
                    "value": f.get("val"), "unit": unit, "form": f.get("form"),
                    "fy": f.get("fy"), "fp": f.get("fp"), "filed": f.get("filed"),
                    "accession": f.get("accn"), "ingest_date": ingest_date, "reject_reason": None,
                }
                row["reject_reason"] = validate(row, spec, today)
                if row["reject_reason"]:
                    rejects.append(row)
                    continue
                key = (row["metric"], row["period_start"], row["period_end"])
                rank = (spec["priority"], _neg_date(row["filed"]))
                if key not in candidates or rank < candidates[key][0]:
                    candidates[key] = (rank, row)
    return [r for _, r in candidates.values()] + rejects


def _neg_date(s):
    # smaller tuple = better, so negate the filing date ordinal (latest filing wins)
    return -(_d(s).toordinal()) if s else 0


def validate(row, spec, today):
    if row["value"] is None:
        return "missing_value"
    if row["unit"] != spec["unit"]:
        return "unexpected_unit"
    if not row["period_end"]:
        return "missing_period_end"
    if spec["kind"] == "flow" and not row["period_start"]:
        return "missing_period_start"
    if row["period_start"] and row["period_end"] < row["period_start"]:
        return "period_end_before_start"
    if _d(row["period_end"]) > today:
        return "future_period"
    if row["metric"] == "total_assets" and row["value"] < 0:
        return "negative_assets"
    if row["metric"] == "revenue" and row["value"] < 0:
        return "negative_revenue"
    if not row["filed"] or not row["accession"]:
        return "missing_filing_reference"
    return None


def flatten_fred(raw_text, series_id, ingest_date):
    """FRED observations -> rows. FRED marks missing values with '.', these are
    dropped (they are normal, e.g. bank holidays for DGS10), not rejected."""
    doc = json.loads(raw_text)
    rows = []
    for o in doc.get("observations", []):
        v = o.get("value")
        if v in (None, ".", ""):
            continue
        rows.append({"series_id": series_id, "obs_date": o["date"], "value": float(v),
                     "ingest_date": ingest_date})
    return rows


def run_trigger(event, ingest_date, today):
    """How was this run started? Written into every run summary so the history is honest:
    'schedule' = EventBridge, 'manual' = invoked by hand for today, 'backfill' = invoked by
    hand with an ingest_date other than today (the data is fetched today, labelled with that date)."""
    if (event or {}).get("source") == "aws.events":
        return "schedule"
    return "manual" if ingest_date == today else "backfill"


def to_jsonl(rows, drop=("ingest_date", "reject_reason")):
    """Rows -> JSON Lines text for the curated zone. `ingest_date` is the S3
    partition (not a column) and `reject_reason` is only kept for rejects."""
    return "".join(json.dumps({k: v for k, v in r.items() if k not in drop}) + "\n" for r in rows)
