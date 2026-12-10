# 6. Data sources, terms, GenAI

| | SEC EDGAR XBRL API | FRED API |
|---|---|---|
| Provides | Company fundamentals | Macro series |
| Endpoint | `https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json` | `https://api.stlouisfed.org/fred/series/observations` |
| Access | Free, no key, descriptive User-Agent with contact e-mail | Free API key (stored in Secrets Manager) |
| Usage | ~30 calls/day, ~5 req/s | 7 calls/day (5 until 2026-12-09) |
| Terms | Fair access limit 10 req/s: https://www.sec.gov/os/accessing-edgar-data | Check per-series copyright notes, internal use only: https://fred.stlouisfed.org/docs/api/fred/ |

Second source type: `config/watchlist.csv` and `config/tag_mapping.csv` (reference data uploaded to S3).

## GenAI statement
No dataset in this project is synthetic: all data comes from the SEC and FRED APIs, so no data-generation prompts are needed.
GenAI (Claude) was used to help draft code and documentation, and to propose the first version of `watchlist.csv`.
> Before submitting: verify every CIK in `watchlist.csv` against https://www.sec.gov/search-filings/cik-lookup and, if the examiners want it, paste the prompts you actually used here.
