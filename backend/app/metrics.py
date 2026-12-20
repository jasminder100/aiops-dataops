from datetime import datetime
from statistics import median


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _first(incident: dict, action: str):
    for a in incident.get("audit", []):
        if a["action"] == action:
            return a
    return None


def compute(incidents: list) -> dict:
    incidents = [i for i in incidents if i.get("status") != "archived"]
    per = []
    for inc in incidents:
        if inc.get("status") != "recovered" or not inc.get("recovered_at"):
            continue
        rec = _t(inc["recovered_at"])
        started = _first(inc, "playbook_started")
        approved = _first(inc, "approved")
        selected = _first(inc, "playbook_selected")
        repair = round((rec - _t(started["time"])).total_seconds(), 1) if started else None
        wait = None
        if approved and selected:
            wait = round((_t(approved["time"]) - _t(selected["time"])).total_seconds(), 1)
        per.append({
            "id": inc["id"],
            "incident_type": inc["incident_type"],
            "mttr_seconds": inc.get("mttr_seconds"),
            "repair_seconds": repair,
            "approval_wait_seconds": wait,
            "human_approved": approved is not None,
        })

    repairs = [p["repair_seconds"] for p in per if p["repair_seconds"] is not None]
    mttrs = [p["mttr_seconds"] for p in per if p["mttr_seconds"] is not None]
    return {
        "total": len(incidents),
        "recovered": len(per),
        "auto_fixed": sum(1 for p in per if not p["human_approved"]),
        "human_approved_fixed": sum(1 for p in per if p["human_approved"]),
        "median_repair_seconds": round(median(repairs), 1) if repairs else None,
        "median_mttr_seconds": round(median(mttrs), 1) if mttrs else None,
        "per_incident": per,
    }
