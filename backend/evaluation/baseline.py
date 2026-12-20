import csv
import random
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

from app import airflow_client as ac

DAG = "manual_baseline"
SCENARIOS = ["credential_expiry", "cluster_down", "quota_exceeded", "data_quality", "schema_drift", "bad_code"]
RECOVERY_CSV = Path(__file__).parent / "manual_baseline.csv"
FULL_CSV = Path(__file__).parent / "manual_full_handling.csv"


def list_runs():
    r = httpx.get(f"{ac.AIRFLOW_URL}/api/v2/dags/{DAG}/dagRuns", headers=ac._headers(),
                  params={"limit": 50}, timeout=15)
    r.raise_for_status()
    return r.json()["dag_runs"]


def parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def append_row(path, scenario, secs):
    is_new = not path.exists()
    with path.open("a", newline="") as fh:
        w = csv.writer(fh)
        if is_new:
            w.writerow(["incident_type", "seconds"])
        w.writerow([scenario, secs])


def one_round():
    scenario = random.choice(SCENARIOS)
    run_id = ac.trigger_run(DAG, {"scenario": scenario})
    print(f"\nTriggered a failing run ({scenario}). Waiting for it to fail...")
    failed_end = None
    while failed_end is None:
        time.sleep(2)
        for r in list_runs():
            if r["dag_run_id"] == run_id and r["state"] == "failed" and r.get("end_date"):
                failed_end = parse(r["end_date"])
    print(f"\n*** The pipeline FAILED at {failed_end.astimezone().strftime('%H:%M:%S')} ***")
    print("Handle it by hand, like an on-call engineer, WITHOUT the AIOps dashboard:")
    print("  1. Open http://localhost:8080 -> manual_baseline -> find the failed run")
    print("  2. Open the transform task and read its log to find the cause")
    print('  3. Click Trigger, put {"scenario": "none"} in the config box, and run it')
    print("The recovery timer stops by itself when a successful run finishes. Waiting...")
    deadline = time.time() + 30 * 60
    while time.time() < deadline:
        time.sleep(2)
        for r in list_runs():
            if r["dag_run_id"] == run_id or r["state"] != "success":
                continue
            if not r.get("end_date") or not r.get("start_date"):
                continue
            # a real recovery run must have STARTED after the failure
            if parse(r["start_date"]) > failed_end:
                secs = round((parse(r["end_date"]) - failed_end).total_seconds(), 1)
                append_row(RECOVERY_CSV, scenario, secs)
                print(f"\nRecovered. Manual recovery took {secs}s. Saved to {RECOVERY_CSV.name}")
                print("\nNow finish the on-call job. The clock is still running.")
                print("Type the ticket fields as you would in a real ticket:")
                minimum = {"Title": 20, "Root cause": 30, "Priority": 2, "Owner": 3}
                for label in ("Title", "Root cause", "Priority", "Owner"):
                    while len(input(f"  {label}: ").strip()) < minimum[label]:
                        print(f"    (write a real entry, at least {minimum[label]} characters)")
                print("Now post the incident message in #aiops-alerts in Slack.")
                input("Press Enter when the Slack message is posted... ")
                full = round((datetime.now().astimezone() - failed_end).total_seconds(), 1)
                append_row(FULL_CSV, scenario, full)
                print(f"Full manual handling took {full}s. Saved to {FULL_CSV.name}")
                return
    print("Timed out waiting for a successful run (30 minutes).")


if __name__ == "__main__":
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    for n in range(rounds):
        one_round()
        if n < rounds - 1:
            input("\nPress Enter to start the next round...")
