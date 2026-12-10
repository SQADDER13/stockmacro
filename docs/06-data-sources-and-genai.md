# 6. Data sources, terms, GenAI

| | SEC EDGAR XBRL API | FRED API | Yahoo Finance chart endpoint |
|---|---|---|---|
| Provides | Company fundamentals | Macro series | Daily prices and volume |
| Endpoint | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | `https://api.stlouisfed.org/fred/series/observations` | `https://query1.finance.yahoo.com/v8/finance/chart/<TICKER>` (the endpoint the `yfinance` library wraps) |
| Access | Free, no key, descriptive User-Agent with contact e-mail | Free API key, stored in Secrets Manager | No key, browser-like User-Agent |
| Usage | About 30 calls per day, about 5 requests per second | 7 calls per day (5 in the first two live runs, 12-03 and 12-04) | 30 calls per day, about 2 requests per second (0.5 s pause) |
| Terms | Fair access limit 10 requests per second: https://www.sec.gov/os/accessing-edgar-data | Per-series copyright notes, internal use: https://fred.stlouisfed.org/docs/api/fred/ | Personal use; the project is built for coursework and not redistributed |

Reference data: `config/watchlist.csv` (30 companies with CIK and ticker) and `config/tag_mapping.csv` (XBRL tag to metric) are uploaded to S3 and drive the ingestion.

## GenAI statement

All data in this project comes from the SEC, FRED and Yahoo Finance APIs; no dataset is synthetic, so no data-generation prompts are needed. GenAI (Claude) was used to help draft code and documentation and to propose the first version of `watchlist.csv`.
