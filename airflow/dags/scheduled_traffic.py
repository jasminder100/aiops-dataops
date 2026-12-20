import os
import json
import random
import traceback
import urllib.request
from datetime import datetime

# Works on both Airflow 2 and Airflow 3
try:
    from airflow.sdk import DAG
    from airflow.providers.standard.operators.python import PythonOperator
except ImportError:
    from airflow import DAG
    from airflow.operators.python import PythonOperator

BACKEND_URL = "http://host.docker.internal:8010/events/failure"

SCENARIOS = {
    "credential_expiry": "AuthenticationError: 401 Unauthorized - service principal secret expired for connection 'sales_db'",
    "schema_drift": "SchemaMismatchError: column 'customer_id' not found in source table 'orders' (expected 12 columns, found 11)",
    "quota_exceeded": "QuotaExceededError: 429 Too Many Requests - API quota limit reached for storage account 'datalake01'",
    "cluster_down": "ConnectionError: could not connect to compute cluster 'etl-cluster-01' - cluster is TERMINATED",
    "bad_code": "TypeError: unsupported operand type(s) for +: 'int' and 'str' in transform_orders.py line 42",
    "data_quality": "DataQualityError: null rate 38% in column 'amount' exceeds threshold of 5%",
}


def report_failure(context):
    """Runs when a task fails. Must never break the pipeline itself."""
    try:
        ti = context.get("task_instance")
        exc = context.get("exception")
        log_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)) if exc else "unknown error"
        payload = {
            "dag_id": getattr(ti, "dag_id", "unknown"),
            "task_id": getattr(ti, "task_id", "unknown"),
            "run_id": str(context.get("run_id", "unknown")),
            "log_text": log_text,
            "log_url": getattr(ti, "log_url", None),
        }
        req = urllib.request.Request(
            BACKEND_URL,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "X-Event-Secret": os.environ.get("AIOPS_EVENT_SECRET", "")},
        )
        urllib.request.urlopen(req, timeout=5)
        print("Failure reported to AIOps backend.")
    except Exception as e:
        print(f"Could not report failure to backend: {e}")


def extract():
    print("Starting extract step...")
    print("Read 10,000 rows from source.")


def transform(**context):
    scenario = context["params"].get("scenario", "weighted")
    if scenario == "none":
        print("Transform completed successfully (healthy run).")
        return
    if scenario == "weighted":
        # about 40% of scheduled runs succeed, the rest fail in a random way
        if random.random() < 0.4:
            print("Transform completed successfully (healthy run).")
            return
        scenario = "random"
    if scenario == "random":
        scenario = random.choice(list(SCENARIOS))
    print(f"Starting transform step... (simulating: {scenario})")
    print(f"ERROR: {SCENARIOS[scenario]}")
    raise RuntimeError(f"[{scenario}] {SCENARIOS[scenario]}")


def load():
    print("Loading data to warehouse...")


with DAG(
    dag_id="daily_sales_etl",
    start_date=datetime(2026, 1, 1),
    schedule="*/10 * * * *",
    catchup=False,
    params={"scenario": "weighted"},
    default_args={"retries": 0, "on_failure_callback": report_failure},
    tags=["aiops", "scheduled"],
) as dag:
    t1 = PythonOperator(task_id="extract", python_callable=extract)
    t2 = PythonOperator(task_id="transform", python_callable=transform)
    t3 = PythonOperator(task_id="load", python_callable=load)

    t1 >> t2 >> t3
