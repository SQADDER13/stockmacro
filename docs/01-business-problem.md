# 1. Business problem (use case)

Equity analysts need company fundamentals (revenue, net income, total assets, operating cash flow, EPS) *in the
context of* the macro environment (rates, inflation, unemployment, growth, yields). Today the two worlds are separate:

| | As-is | To-be |
|---|---|---|
| Collection | Filings and macro series downloaded by hand | Daily automated load from two public APIs and one unofficial price feed |
| Cleaning | XBRL tag and unit differences fixed manually in Excel | Tag mapping, unit checks, de-duplication, rejects table |
| Integration | Copy/paste, one-off lookups | One view: company x quarter x macro, queryable with SQL |
| Latency | Days after a filing | New filings in the curated table the next day |
| Audit | None | Raw data stored unchanged, every daily load logged |

**Scope:** about 30 US-listed companies, 5 metrics, 7 macro series: `FEDFUNDS`, `CPIAUCSL`, `UNRATE`, `GDPC1`, `DGS10`, and since 2026-12-10 two further daily Treasury series, `DGS2` (2-year yield) and `T10Y2Y` (10-year minus 2-year spread), added so the macro side also changes every business day.
**Third source (added 2026-12-10):** daily end-of-day prices of the same 30 companies from Yahoo Finance, so fundamentals and macro can be read next to the market's reaction (see `07-yahoo-finance-extension.md`).
**Out of scope:** intraday prices, valuation models, non-US issuers.
