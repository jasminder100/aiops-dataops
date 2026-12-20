import time
from datetime import datetime, timezone

from app import airflow_client, notifier, store, tickets

# risk: "safe" runs automatically, "risky" waits for human approval.
# rerun: after the steps, start a real new run of the pipeline in Airflow.
PLAYBOOKS = {
    "retry_with_backoff": {
        "risk": "safe", "rerun": True,
        "description": "Wait with exponential backoff, then re-run the pipeline",
        "steps": ["Wait 2s (backoff attempt 1)"],
    },
    "restart_cluster": {
        "risk": "safe", "rerun": True,
        "description": "Restart the compute cluster, then re-run the pipeline",
        "steps": ["Request cluster restart", "Wait for cluster healthy"],
    },
    "rotate_secret_with_approval": {
        "risk": "risky", "rerun": True,
        "description": "Rotate the expired credential, update the secret store, then re-run",
        "steps": ["Generate new secret", "Update secret store"],
    },
    "rollback_last_deploy": {
        "risk": "risky", "rerun": True,
        "description": "Roll back the last code deployment, then re-run",
        "steps": ["Identify last deployment", "Roll back to previous version"],
    },
    "notify_owner_and_pause": {
        "risk": "risky", "rerun": False,
        "description": "Pause the pipeline and notify the data owner about the schema change",
        "steps": ["Pause the pipeline schedule", "Notify the data owner"],
    },
    "quarantine_data_and_notify": {
        "risk": "risky", "rerun": False,
        "description": "Quarantine the bad batch and notify the data owner",
        "steps": ["Move the bad batch to quarantine", "Notify the data owner"],
    },
    "manual_review": {
        "risk": "risky", "rerun": False,
        "description": "No automatic fix is known; a human must review",
        "steps": ["Assign to on-call engineer"],
    },
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_action(incident: dict, actor: str, action: str, detail: str = ""):
    incident.setdefault("audit", []).append(
        {"time": now(), "actor": actor, "action": action, "detail": detail}
    )
    if incident.get("id"):
        store.save(incident)


def effective_risk(incident: dict) -> str:
    """An AI classification is a guess, so it never runs automatically."""
    pb = PLAYBOOKS.get(incident["suggested_playbook"], PLAYBOOKS["manual_review"])
    return "risky" if incident.get("classified_by") == "ai" else pb["risk"]


def plan_playbook(incident: dict):
    """Decide whether to run now or wait for approval."""
    name = incident["suggested_playbook"]
    pb = PLAYBOOKS.get(name, PLAYBOOKS["manual_review"])
    incident["playbook"] = {"name": name, "risk": pb["risk"], "description": pb["description"]}
    risk = effective_risk(incident)
    incident["playbook"]["risk"] = risk
    if risk == "safe":
        incident["status"] = "auto_recovering"
        log_action(incident, "system", "playbook_selected", f"{name} (safe, running automatically)")
        execute_playbook(incident, actor="system")
    else:
        incident["status"] = "awaiting_approval"
        log_action(incident, "system", "playbook_selected", f"{name} (risky, waiting for human approval" + (" - type was guessed by AI, so a human must confirm)" if incident.get("classified_by") == "ai" else ")"))


def _mark_recovered(incident: dict, actor: str):
    detected = datetime.fromisoformat(incident["detected_at"])
    seconds = round((datetime.now(timezone.utc) - detected).total_seconds(), 1)
    incident["status"] = "recovered"
    incident["recovered_at"] = now()
    incident["mttr_seconds"] = seconds
    log_action(incident, actor, "recovered", f"MTTR {seconds}s")
    tickets.resolve(incident)
    notifier.recovered(incident)


def _rerun_pipeline(incident: dict, actor: str):
    dag_id = incident["dag_id"]
    try:
        run_id = airflow_client.trigger_run(
            dag_id, {"scenario": "none", "retry_of": incident["run_id"]}
        )
        incident["retry_run_id"] = run_id
        log_action(incident, actor, "pipeline_rerun_started", run_id)
        for _ in range(30):  # wait up to ~90 seconds
            time.sleep(3)
            state = airflow_client.get_run_state(dag_id, run_id)
            if state == "success":
                log_action(incident, actor, "pipeline_rerun_succeeded", run_id)
                _mark_recovered(incident, actor)
                return
            if state == "failed":
                log_action(incident, actor, "pipeline_rerun_failed", run_id)
                incident["status"] = "recovery_failed"
                return
        log_action(incident, actor, "pipeline_rerun_timeout", run_id)
        incident["status"] = "recovery_failed"
    except Exception as e:
        log_action(incident, actor, "pipeline_rerun_error", str(e)[:300])
        incident["status"] = "recovery_failed"


def _execute_playbook(incident: dict, actor: str):
    name = incident["playbook"]["name"]
    pb = PLAYBOOKS.get(name, PLAYBOOKS["manual_review"])
    log_action(incident, actor, "playbook_started", name)
    for step in pb["steps"]:
        time.sleep(1)  # pretend the step takes a moment (simulated)
        log_action(incident, actor, "step_done", step + " (simulated)")
    if pb["rerun"]:
        _rerun_pipeline(incident, actor)
    else:
        log_action(incident, actor, "playbook_finished", f"{name} completed (simulated)")
        incident["status"] = "mitigated_simulated"


def execute_playbook(incident: dict, actor: str):
    try:
        _execute_playbook(incident, actor)
    finally:
        store.save(incident)
