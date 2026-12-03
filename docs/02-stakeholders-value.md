# 2. Stakeholders and value

| Stakeholder | Need | Benefit delivered | Measured by |
|---|---|---|---|
| Equity analyst | Current fundamentals without copying | About a day of manual work saved per reporting season | Freshness KPI, number of manual steps removed |
| Portfolio manager | Results in macro context | Faster decisions from one dashboard | `company_quarter_macro` view, dashboard |
| Compliance | Evidence of what data was used | Raw zone is immutable, every run logged with counts and failures | `logs/runs/`, Step Functions history |
| IT / owner | Low operations effort and cost | Serverless, alarms on failure and on missed runs, budget alert | Reliability and cost KPIs |
