# StockMacro: SEC filings, macro data and market prices in one SQL view

**One query answers the question every equity analyst asks: how did this company perform in the context of rates, inflation and the market's reaction?**

StockMacro is a serverless AWS data pipeline that loads **company fundamentals (SEC EDGAR)**, **macro indicators (FRED)** and **daily prices (Yahoo Finance)** every day, validates them, and serves them as a single quarterly dataset in Athena. Raw data is kept unchanged for audit, bad records are separated into a rejects table, and the result is one SQL view: company x quarter x macro x price.

| At a glance | |
|---|---|
| Coverage | 30 US-listed companies, 5 fundamentals, 7 macro series, 5 years of daily prices |
| Sources | SEC EDGAR XBRL API, FRED API, Yahoo Finance chart endpoint |
| Schedule | Daily, 17:00 UTC (Amazon EventBridge) |
| Data quality | Raw zone stored unchanged, 0 rejected rows across all loads, 17 unit tests on the cleaning rules |
| Freshness | A new filing is queryable the next day (NVIDIA 10-Q filed 2026-12-09, visible 2026-12-10) |
| Cost | About 1.9 USD per month estimated; 0.08 USD actual for 1-10 December |
| Stack | AWS Lambda, S3, Athena, Glue Data Catalog, EventBridge, Secrets Manager |

## What you get

- **One view instead of three downloads.** `company_quarter_market` joins fundamentals, macro and price on the calendar quarter. Apple, for example: net margin 27.2 %, fed funds 3.63 %, 10-year yield 4.42 %, close 289.36, price change +14.0 % for the quarter ending 2026-06-27.
- **Trustworthy numbers.** XBRL tag mapping, unit checks, de-duplication of restated filings and price sanity rules run on every load. Every rejected row is stored with its reason.
- **Audit trail.** Every API response is stored as received. Each day writes a run summary with counts, failures and how the run was started.
- **Always current.** Append-only daily snapshots with `*_latest` views and partition projection: tomorrow's data is queryable without crawlers or manual repair.
- **Near-zero running cost.** No always-on component. Everything is pay per use.

## Documentation

| Doc | Content |
|---|---|
| [docs/01-business-problem.md](docs/01-business-problem.md) | Use case, as-is and to-be |
| [docs/02-stakeholders-value.md](docs/02-stakeholders-value.md) | Target audience and business benefits |
| [docs/03-architecture-and-costs.md](docs/03-architecture-and-costs.md) | Pipeline design, decisions, cost |
| [docs/04-kpis.md](docs/04-kpis.md) | KPIs, references, how each one is measured in the pipeline |
| [docs/05-implementation.md](docs/05-implementation.md) | Code walkthrough, deployment, daily run evidence, interpretation |
| [docs/06-data-sources-and-genai.md](docs/06-data-sources-and-genai.md) | The three APIs, terms of use, GenAI statement |
| [docs/07-yahoo-finance-extension.md](docs/07-yahoo-finance-extension.md) | Third source: daily prices, design, KPIs, results |
| [docs/evidence-2026-12-10.md](docs/evidence-2026-12-10.md) | Unedited query output behind the tables |
| [slides/](slides/) | 8-minute presentation (LaTeX/beamer source) |

## Repository layout

```
config/   watchlist.csv (30 companies), tag_mapping.csv (XBRL tag -> metric)
src/      ingest_edgar.py, ingest_fred.py, ingest_yahoo.py (Lambda handlers), transform.py (cleaning logic)
infra/    template.yaml (CloudFormation / SAM)
sql/      ddl.sql, views.sql, kpi_queries.sql, ddl_prices.sql, views_prices.sql, kpi_prices.sql
tests/    unit tests for every cleaning rule, end-to-end Lambda tests with a fake S3
scripts/  deploy.sh, run_sql.py, collect_evidence.py
docs/     project documentation
slides/   presentation
```

## Quick start (AWS Academy Learner Lab, CloudShell)

```bash
aws secretsmanager create-secret --name stockmacro/fred-api-key --secret-string "<FRED_KEY>" --region us-east-1
./scripts/deploy.sh "Your Name you@example.com"
# create tables and views in the Athena workgroup stockmacro-wg:
python3 scripts/run_sql.py sql/ddl.sql <BUCKET>
python3 scripts/run_sql.py sql/views.sql <BUCKET>
python3 scripts/run_sql.py sql/ddl_prices.sql <BUCKET>
python3 scripts/run_sql.py sql/views_prices.sql <BUCKET>
# first loads by hand, then the daily 17:00 UTC schedule takes over
aws lambda invoke --function-name stockmacro-ingest-fred  --region us-east-1 /dev/null
aws lambda invoke --function-name stockmacro-ingest-edgar --region us-east-1 /dev/null
aws lambda invoke --function-name stockmacro-ingest-yahoo --region us-east-1 /dev/null
```

Run the tests locally, no AWS needed: `python -m pytest tests`

## Info

Domonkos Csontos, Large-Scale Data Architectures, final project.

## Declaration on the use of generative AI
I, the undersigned student **Csontos Domonkos**, declare that I have used a generative artificial intelligence system or service to complete the final project related to the subject *Large-Scale Data Architectures* as follows:

* Name and version of system: **Claude Sonnet**, purpose: help with writing/debugging code; explanation of concepts; language / text editing 

I have reviewed all generated content with a critical eye. 
