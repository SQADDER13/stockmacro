# From SEC filings to one macro-aware dashboard

Serverless AWS pipeline (three Lambda functions, S3, Athena) that combines **company fundamentals (SEC EDGAR)**, **macro indicators (FRED)** and **daily prices (Yahoo Finance)**
into one validated, SQL-queryable quarterly dataset (Athena views). Runs daily in `us-east-1` (AWS Academy Learner Lab; all roles use the pre-made `LabRole`).

| Doc | Content |
|---|---|
| [docs/01-business-problem.md](docs/01-business-problem.md) | Use case, as-is / to-be |
| [docs/02-stakeholders-value.md](docs/02-stakeholders-value.md) | Target audience and business benefits |
| [docs/03-architecture-and-costs.md](docs/03-architecture-and-costs.md) | Pipeline design, decisions, cost estimate |
| [docs/04-kpis.md](docs/04-kpis.md) | KPIs, references, how they are measured |
| [docs/05-implementation.md](docs/05-implementation.md) | Code walkthrough, deployment, run evidence, results |
| [docs/06-data-sources-and-genai.md](docs/06-data-sources-and-genai.md) | APIs, licences, GenAI usage statement |
| [docs/07-yahoo-finance-extension.md](docs/07-yahoo-finance-extension.md) | Third source: daily prices, design, risks, KPIs |

```
config/   watchlist.csv (30 companies), tag_mapping.csv (XBRL tag -> metric)
src/      ingest_edgar.py, ingest_fred.py, ingest_yahoo.py (Lambda handlers), transform.py (pure cleaning logic)
infra/    template.yaml (CloudFormation / SAM)
sql/      ddl.sql, views.sql (EDGAR x FRED join), kpi_queries.sql, ddl_prices.sql, views_prices.sql (+ Yahoo), kpi_prices.sql
tests/    unit tests (cleaning rules) and an end-to-end tests of the Lambdas with a fake S3
scripts/  deploy.sh
```

## Quick start (AWS Academy Learner Lab, run in CloudShell)
```bash
aws secretsmanager create-secret --name stockmacro/fred-api-key --secret-string "<FRED_KEY>" --region us-east-1
./scripts/deploy.sh "Your Name you@example.com"
# run sql/ddl.sql (replace <BUCKET>) and sql/views.sql in the Athena workgroup stockmacro-wg,
# then sql/ddl_prices.sql and sql/views_prices.sql the same way (python3 scripts/run_sql.py <file> <BUCKET>)
aws lambda invoke --function-name stockmacro-ingest-fred  --region us-east-1 /dev/null   # first run by hand,
aws lambda invoke --function-name stockmacro-ingest-edgar --region us-east-1 /dev/null   # then scheduled daily 17:00 UTC
aws lambda invoke --function-name stockmacro-ingest-yahoo --region us-east-1 /dev/null   # prices (history load: see docs/07)
```
Unit tests: `python -m pytest tests` (no AWS needed).
