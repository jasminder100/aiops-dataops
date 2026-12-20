import os

import httpx

AIRFLOW_URL = os.getenv("AIRFLOW_URL", "http://localhost:8080")
AIRFLOW_USER = os.getenv("AIRFLOW_USER", "airflow")
AIRFLOW_PASSWORD = os.getenv("AIRFLOW_PASSWORD", "airflow")


def _headers() -> dict:
    r = httpx.post(
        f"{AIRFLOW_URL}/auth/token",
        json={"username": AIRFLOW_USER, "password": AIRFLOW_PASSWORD},
        timeout=10,
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def trigger_run(dag_id: str, conf: dict) -> str:
    r = httpx.post(
        f"{AIRFLOW_URL}/api/v2/dags/{dag_id}/dagRuns",
        headers=_headers(),
        json={"logical_date": None, "conf": conf},
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["dag_run_id"]


def get_run_state(dag_id: str, run_id: str) -> str:
    r = httpx.get(
        f"{AIRFLOW_URL}/api/v2/dags/{dag_id}/dagRuns/{run_id}",
        headers=_headers(),
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["state"]
