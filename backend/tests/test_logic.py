from datetime import datetime

from app import metrics, tickets
from app.playbooks import effective_risk


def test_ai_guess_never_runs_automatically():
    assert effective_risk({"suggested_playbook": "restart_cluster", "classified_by": "ai"}) == "risky"


def test_rule_match_keeps_playbook_risk():
    assert effective_risk({"suggested_playbook": "restart_cluster", "classified_by": "rules"}) == "safe"
    assert effective_risk({"suggested_playbook": "rotate_secret_with_approval", "classified_by": "rules"}) == "risky"


def test_ticket_sla_matches_priority():
    t = tickets.new_ticket({"suggested_priority": "P1", "dag_id": "simulated_pipeline"})
    hours = (datetime.fromisoformat(t["sla_due_at"]) - datetime.fromisoformat(t["created_at"])).total_seconds() / 3600
    assert round(hours) == 4
    assert t["status"] == "open" and t["breached"] is False


def test_metrics_separate_repair_from_waiting():
    auto = {"id": 1, "incident_type": "cluster_down", "status": "recovered",
            "recovered_at": "2026-12-20T10:00:10+00:00", "mttr_seconds": 10.0,
            "audit": [{"time": "2026-12-20T10:00:04+00:00", "actor": "system", "action": "playbook_started", "detail": ""}]}
    human = {"id": 2, "incident_type": "credential_expiry", "status": "recovered",
             "recovered_at": "2026-12-20T11:00:46+00:00", "mttr_seconds": 3646.0,
             "audit": [
                 {"time": "2026-12-20T10:00:00+00:00", "actor": "system", "action": "playbook_selected", "detail": ""},
                 {"time": "2026-12-20T11:00:00+00:00", "actor": "human", "action": "approved", "detail": ""},
                 {"time": "2026-12-20T11:00:40+00:00", "actor": "human-approved", "action": "playbook_started", "detail": ""}]}
    archived = {"id": 3, "status": "archived"}
    m = metrics.compute([auto, human, archived])
    assert m["total"] == 2 and m["recovered"] == 2
    assert m["auto_fixed"] == 1 and m["human_approved_fixed"] == 1
    assert m["per_incident"][1]["repair_seconds"] == 6.0
    assert m["per_incident"][1]["approval_wait_seconds"] == 3600.0
