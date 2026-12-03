# From SEC filings to one macro-aware dashboard

Serverless AWS pipeline (two Lambda functions, S3, Athena) that combines **company fundamentals (SEC EDGAR)** with **macro indicators (FRED)**
into one validated, SQL-queryable quarterly dataset (Athena views). Runs daily in `us-east-1` (AWS Academy Learner Lab; all roles use the pre-made `LabRole`).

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
src/      ingest_edgar.py, ingest_fred.py (Lambda handlers), transform.py (pure cleaning logic)
infra/    template.yaml (CloudFormation / SAM)
sql/      ddl.sql, views.sql (EDGAR x FRED join), kpi_queries.sql
tests/    unit tests (cleaning rules) and an end-to-end test of both Lambdas with a fake S3
scripts/  deploy.sh
```

## Quick start (AWS Academy Learner Lab, run in CloudShell)
```bash
aws secretsmanager create-secret --name stockmacro/fred-api-key --secret-string "<FRED_KEY>" --region us-east-1
./scripts/deploy.sh "Your Name you@example.com"
# run sql/ddl.sql (replace <BUCKET>) and sql/views.sql in the Athena workgroup stockmacro-wg
aws lambda invoke --function-name stockmacro-ingest-fred  --region us-east-1 /dev/null   # first run by hand,
aws lambda invoke --function-name stockmacro-ingest-edgar --region us-east-1 /dev/null   # then scheduled daily 06:00 UTC
```
Unit tests: `python -m pytest tests` (no AWS needed).
