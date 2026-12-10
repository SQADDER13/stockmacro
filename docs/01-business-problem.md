# 1. Business problem (use case)

## The analyst's question

> How did a company perform *in the context of* rates, inflation and the market's reaction?

Answering it takes three kinds of data that live in three different places: company fundamentals (revenue, net income, total assets, EPS) from SEC filings, macro indicators (policy rate, inflation, unemployment, growth, yields) from FRED, and end-of-day prices from the market. StockMacro brings them together in one validated, SQL-queryable dataset that refreshes every day.

## From manual to automated

| | As-is | To-be with StockMacro |
|---|---|---|
| Collection | Filings, macro series and prices downloaded by hand | Daily automated load from three sources: two public APIs and one price feed |
| Cleaning | XBRL tag and unit differences fixed manually in Excel | Tag mapping, unit checks, de-duplication, rejects table with reasons |
| Integration | Copy/paste, one-off lookups | One view: company x quarter x macro x price, queryable with SQL |
| Latency | Days after a filing | New filings in the curated table the next day |
| Audit | None | Raw data stored unchanged, every daily load logged with counts and failures |

## Goal

Thirty US companies, one daily batch, new filings visible within one day, running cost of about 2 USD per month.

## Scope

| Dimension | Content |
|---|---|
| Companies | About 30 US-listed companies (`config/watchlist.csv`) |
| Fundamentals | 5 metrics per quarter: revenue, net income, total assets, operating cash flow, EPS |
| Macro | 7 FRED series: `FEDFUNDS`, `CPIAUCSL`, `UNRATE`, `GDPC1`, `DGS10`, plus the daily Treasury series `DGS2` (2-year yield) and `T10Y2Y` (10-year minus 2-year spread), which make the macro side change every business day |
| Prices | Daily end-of-day prices and volume for the same 30 companies, 5 years of history plus a daily load (see `07-yahoo-finance-extension.md`) |
