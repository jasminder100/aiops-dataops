import os
from datetime import datetime, timedelta, timezone

# Hours allowed to resolve, by priority. SLA_SCALE shrinks them for testing.
SLA_HOURS = {"P1": 4, "P2": 8, "P3": 24, "P4": 72}
SLA_SCALE = float(os.getenv("SLA_SCALE", "1"))
ESCALATE_TO = {"P4": "P3", "P3": "P2", "P2": "P1", "P1": "P1"}

# Sample ownership data for the demo. In real life this comes from a catalog.
OWNERS = {
    "default": {"owner": "dataops-oncall", "bu": "Data Platform"},
    "simulated_pipeline": {"owner": "dataops-oncall", "bu": "Finance Analytics"},
}
BLAST_RADIUS = {
    "simulated_pipeline": ["sales_dashboard", "finance_reports"],
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def _log(incident: dict, actor: str, action: str, detail: str = ""):
    incident.setdefault("audit", []).append(
        {"time": now().isoformat(), "actor": actor, "action": action, "detail": detail}
    )


def new_ticket(incident: dict) -> dict:
    prio = incident["suggested_priority"]
    created = now()
    info = OWNERS.get(incident["dag_id"], OWNERS["default"])
    return {
        "key": None,  # set once the incident id is known
        "status": "open",
        "priority": prio,
        "owner": info["owner"],
        "bu_tag": info["bu"],
        "blast_radius": BLAST_RADIUS.get(incident["dag_id"], []),
        "created_at": created.isoformat(),
        "acknowledged_at": created.isoformat(),
        "ack_sent_to": "requester (simulated email)",
        "sla_due_at": (created + timedelta(hours=SLA_HOURS[prio] * SLA_SCALE)).isoformat(),
        "breached": False,
        "escalation_level": 0,
    }


def resolve(incident: dict):
    t = incident.get("ticket")
    if t and t["status"] == "open":
        t["status"] = "resolved"
        t["resolved_at"] = now().isoformat()
        _log(incident, "system", "ticket_resolved", t["key"] or "")


def view(incident: dict) -> dict:
    t = incident["ticket"]
    due = datetime.fromisoformat(t["sla_due_at"])
    created = datetime.fromisoformat(t["created_at"])
    return {
        "ticket": t["key"],
        "incident_id": incident["id"],
        "title": f"{incident['incident_type']} in {incident['dag_id']}.{incident['task_id']}",
        "status": t["status"],
        "priority": t["priority"],
        "owner": t["owner"],
        "bu_tag": t["bu_tag"],
        "breached": t["breached"],
        "escalation_level": t["escalation_level"],
        "age_minutes": round((now() - created).total_seconds() / 60, 1),
        "sla_minutes_remaining": round((due - now()).total_seconds() / 60, 1),
    }


def check_aging() -> list:
    """Find open tickets past their SLA, flag them and escalate once."""
    from app import store  # imported here to keep modules independent

    breached = []
    for inc in store.list_all():
        t = inc.get("ticket")
        if not t or t["status"] != "open" or t["breached"]:
            continue
        if now() <= datetime.fromisoformat(t["sla_due_at"]):
            continue
        old = t["priority"]
        t["breached"] = True
        t["escalation_level"] += 1
        t["priority"] = ESCALATE_TO[old]
        _log(inc, "system", "sla_breached", f"{t['key']} open past SLA")
        _log(inc, "system", "auto_escalated", f"priority {old} -> {t['priority']}, owner {t['owner']}")
        store.save(inc)
        from app import notifier
        notifier.sla_breach(inc)
        print(f"SLA BREACH {t['key']}: escalated {old} -> {t['priority']} (Slack alert comes in a later step)")
        breached.append(view(inc))
    return breached
