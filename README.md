# From SEC filings to one macro-aware dashboard

Serverless AWS pipeline that combines **company fundamentals (SEC EDGAR)** with **macro indicators (FRED)**
into one validated, SQL-queryable quarterly dataset and a QuickSight dashboard. Runs daily, region `eu-central-1`.

| Doc | Content |
|---|---|
| [docs/01-business-problem.md](docs/01-business-problem.md) | Use case, as-is / to-be |
| [docs/02-stakeholders-value.md](docs/02-stakeholders-value.md) | Target audience and business benefits |
| [docs/03-architecture-and-costs.md](docs/03-architecture-and-costs.md) | Pipeline design, decisions, cost estimate |
| [docs/04-kpis.md](docs/04-kpis.md) | KPIs, references, how they are measured |
| [docs/05-implementation.md](docs/05-implementation.md) | Code walkthrough, deployment, run evidence, results |
| [docs/06-data-sources-and-genai.md](docs/06-data-sources-and-genai.md) | APIs, licences, GenAI usage statement |

```
config/   watchlist.csv (30 companies), tag_mapping.csv (XBRL tag -> metric)
src/      Lambda functions: ingest_edgar, ingest_fred
glue/     transform.py (pure cleaning logic), curate_job.py (Spark job)
infra/    template.yaml (AWS SAM), statemachine.asl.json
sql/      ddl.sql, views.sql (EDGAR x FRED join), kpi_queries.sql
tests/    unit tests for the cleaning logic
scripts/  deploy.sh
```

## Quick start
```bash
aws secretsmanager create-secret --name stockmacro/fred-api-key --secret-string "<FRED_KEY>" --region eu-central-1
./scripts/deploy.sh "Your Name you@example.com" you@example.com
# run sql/ddl.sql (replace <BUCKET>) and sql/views.sql in the Athena workgroup stockmacro-wg
aws stepfunctions start-execution --state-machine-arn <StateMachineArn> --region eu-central-1   # first run, then it is scheduled daily 06:00 UTC
```
Unit tests: `python -m pytest tests` (no AWS needed).
