# 6. Data sources, terms, GenAI

| | SEC EDGAR XBRL API | FRED API | Yahoo Finance chart endpoint |
|---|---|---|---|
| Provides | Company fundamentals | Macro series | Daily prices and volume |
| Endpoint | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | `https://api.stlouisfed.org/fred/series/observations` | `https://query1.finance.yahoo.com/v8/finance/chart/<TICKER>` (the endpoint the `yfinance` library wraps) |
| Access | Free, no key, descriptive User-Agent with contact e-mail | Free API key (stored in Secrets Manager) | No key, unofficial, browser-like User-Agent, can rate limit (HTTP 429) or block |
| Usage | ~30 calls/day, ~5 req/s | 7 calls/day (5 in the first two live runs, 12-03 and 12-04) | 30 calls/day, ~2 req/s (0.5 s pause) |
| Terms | Fair access limit 10 req/s: https://www.sec.gov/os/accessing-edgar-data | Check per-series copyright notes, internal use only: https://fred.stlouisfed.org/docs/api/fred/ | No official API terms. Yahoo's terms allow personal use only, so this is for the course project and not for redistribution |

Second source type: `config/watchlist.csv` and `config/tag_mapping.csv` (reference data uploaded to S3).

## GenAI statement
No dataset in this project is synthetic: all data comes from the SEC and FRED APIs, so no data-generation prompts are needed.
GenAI (Claude) was used to help draft code and documentation, and to propose the first version of `watchlist.csv`.
> Before submitting: verify every CIK in `watchlist.csv` against https://www.sec.gov/search-filings/cik-lookup and, if the examiners want it, paste the prompts you actually used here.
