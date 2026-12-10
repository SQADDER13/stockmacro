# 2. Stakeholders and value

StockMacro serves the people who turn filings and market data into decisions, and the people who have to stand behind the numbers.

| Stakeholder | Need | Benefit delivered | Measured by |
|---|---|---|---|
| Equity analyst | Current fundamentals without copying | About a day of manual work saved per reporting season | Freshness KPI, number of manual steps removed (three downloads and the Excel clean-up) |
| Portfolio manager | Results in macro context | Faster decisions from one SQL view instead of three downloads | `company_quarter_macro` and `company_quarter_market` views |
| Compliance | Evidence of what data was used | Raw zone is immutable; every run is logged with counts and failures per day | `logs/runs/` summary files, CloudWatch Logs |
| IT / owner | Low operations effort and cost | Serverless, automatic retries, one run summary file per day, about 2 USD per month | Reliability and cost KPIs |

## Value in one line each

- **Analysts** ask the question once in SQL and get fundamentals, rates, inflation and price reaction side by side.
- **Portfolio managers** compare companies in the same macro quarter without rebuilding the data set.
- **Compliance** can show exactly which API response produced which number, for any day.
- **The owner** runs the whole platform without a server, a cluster or an on-call rota.

Each benefit is tied to a KPI in [04-kpis.md](04-kpis.md), so the sponsor can accept the result against measured values.
