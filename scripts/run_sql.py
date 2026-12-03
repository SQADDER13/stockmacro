"""Run every statement of a .sql file in Athena (workgroup stockmacro-wg), one after another.
Usage (CloudShell): python3 scripts/run_sql.py sql/views.sql [bucket-name-to-replace-<BUCKET>]
Prints the result rows of the last statement if it is a SELECT."""
import re
import sys
import time

import boto3

athena = boto3.client("athena", region_name="us-east-1")
sql = open(sys.argv[1]).read()
if len(sys.argv) > 2:
    sql = sql.replace("<BUCKET>", sys.argv[2])
sql = re.sub(r"--.*", "", sql)
for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
    qid = athena.start_query_execution(QueryString=stmt, WorkGroup="stockmacro-wg")["QueryExecutionId"]
    while True:
        st = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if st["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    print(st["State"], "|", " ".join(stmt.split())[:70], "|", st.get("StateChangeReason", ""))
    if st["State"] == "SUCCEEDED" and stmt.upper().startswith(("SELECT", "WITH")):
        for row in athena.get_query_results(QueryExecutionId=qid)["ResultSet"]["Rows"][:25]:
            print("   ", [c.get("VarCharValue") for c in row["Data"]])
