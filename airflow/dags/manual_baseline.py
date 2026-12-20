import random
from datetime import datetime

# Works on both Airflow 2 and Airflow 3
try:
    from airflow.sdk import DAG
    from airflow.providers.standard.operators.python import PythonOperator
except ImportError:
    from airflow import DAG
    from airflow.operators.python import PythonOperator

SCENARIOS = {
    "credential_expiry": "AuthenticationError: 401 Unauthorized - service principal secret expired for connection 'sales_db'",
    "schema_drift": "SchemaMismatchError: column 'customer_id' not found in source table 'orders' (expected 12 columns, found 11)",
    "quota_exceeded": "QuotaExceededError: 429 Too Many Requests - API quota limit reached for storage account 'datalake01'",
    "cluster_down": "ConnectionError: could not connect to compute cluster 'etl-cluster-01' - cluster is TERMINATED",
    "bad_code": "TypeError: unsupported operand type(s) for +: 'int' and 'str' in transform_orders.py line 42",
    "data_quality": "DataQualityError: null rate 38% in column 'amount' exceeds threshold of 5%",
}


def extract():
    print("Starting extract step...")
    print("Read 10,000 rows from source.")


def transform(**context):
    scenario = context["params"].get("scenario", "random")
    if scenario == "none":
        print("Transform completed successfully (healthy run).")
        return
    if scenario == "random":
        scenario = random.choice(list(SCENARIOS))
    print(f"Starting transform step... (simulating: {scenario})")
    print(f"ERROR: {SCENARIOS[scenario]}")
    raise RuntimeError(f"[{scenario}] {SCENARIOS[scenario]}")


def load():
    print("Loading data to warehouse...")


# No on_failure_callback on purpose: the AIOps system must not see these failures.
with DAG(
    dag_id="manual_baseline",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
    params={"scenario": "random"},
    default_args={"retries": 0},
    tags=["aiops", "baseline"],
) as dag:
    t1 = PythonOperator(task_id="extract", python_callable=extract)
    t2 = PythonOperator(task_id="transform", python_callable=transform)
    t3 = PythonOperator(task_id="load", python_callable=load)

    t1 >> t2 >> t3
