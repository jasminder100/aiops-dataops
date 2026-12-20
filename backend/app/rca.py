import json
import os

import httpx

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
_client = httpx.Client(transport=httpx.HTTPTransport(retries=3), timeout=30)

PROMPT = """You are an expert DataOps/SRE engineer doing root-cause analysis on a failed data pipeline task.

Pipeline: {dag_id}, task: {task_id}
Incident type detected: {incident_type}

Log excerpt:
{log}

Earlier incidents of the same type in this system (context only; the new error may differ, so do not copy their conclusions):
{history}

Respond ONLY with JSON using these keys:
- "summary": one or two plain sentences on what happened
- "probable_causes": list of up to 3 short strings
- "suggested_fixes": list of up to 4 short, concrete steps
- "confidence": a number between 0 and 1
"""

FALLBACKS = {
    "credential_expiry": ("A credential used by the pipeline has expired or is invalid.", ["Expired secret or token", "Rotated credentials not updated"], ["Rotate the secret", "Update it in the secret store", "Re-run the task"]),
    "schema_drift": ("The source data structure changed from what the pipeline expects.", ["Upstream column renamed or removed"], ["Compare source schema to expected schema", "Update the transform", "Notify the data owner"]),
    "quota_exceeded": ("The pipeline hit a rate or usage limit.", ["Too many requests in a short time"], ["Retry with backoff", "Request a higher quota", "Spread out job schedules"]),
    "cluster_down": ("The compute cluster is not reachable.", ["Cluster terminated or crashed"], ["Restart the cluster", "Check cluster logs", "Re-run the task"]),
    "bad_code": ("A code error occurred in the transform step.", ["Recent code change with a bug"], ["Check the stack trace", "Roll back the last deploy", "Fix and re-run"]),
    "data_quality": ("The data failed a quality check.", ["Bad or incomplete upstream data"], ["Quarantine the bad batch", "Check the upstream source", "Re-run after correction"]),
}


def similar_past(incident: dict, all_incidents: list, limit: int = 3) -> list:
    """Recovered incidents of the same type, newest first."""
    found = []
    for i in sorted(all_incidents, key=lambda x: x.get("id", 0), reverse=True):
        if i.get("id") == incident.get("id"):
            continue
        if i.get("incident_type") != incident.get("incident_type"):
            continue
        if i.get("status") != "recovered" or not i.get("rca"):
            continue
        found.append({
            "id": i["id"],
            "ticket": (i.get("ticket") or {}).get("key", "-"),
            "playbook": (i.get("playbook") or {}).get("name", i.get("suggested_playbook", "?")),
            "human_approved": any(a["action"] == "approved" for a in i.get("audit", [])),
            "mttr_seconds": i.get("mttr_seconds"),
            "summary": (i["rca"].get("summary") or "")[:300],
        })
        if len(found) == limit:
            break
    return found


def _history_text(history: list) -> str:
    if not history:
        return "none"
    lines = []
    for h in history:
        who = "after human approval" if h["human_approved"] else "automatically"
        lines.append(f"- {h['ticket']}: recovered {who} by playbook {h['playbook']}. Earlier summary: {h['summary']}")
    return "\n".join(lines)


def fallback_rca(incident_type: str, note: str, based_on: list) -> dict:
    summary, causes, fixes = FALLBACKS.get(
        incident_type,
        ("The failure could not be classified automatically.", ["Unknown"], ["Review the logs manually"]),
    )
    return {"summary": summary, "probable_causes": causes, "suggested_fixes": fixes,
            "confidence": 0.5, "source": "rules", "note": note, "based_on": based_on}


def generate_rca(incident: dict, history: list | None = None) -> dict:
    history = history or []
    based_on = [h["id"] for h in history]
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return fallback_rca(incident["incident_type"], "OPENAI_API_KEY not set", based_on)
    prompt = PROMPT.format(
        dag_id=incident["dag_id"],
        task_id=incident["task_id"],
        incident_type=incident["incident_type"],
        log=incident["log_excerpt"],
        history=_history_text(history),
    )
    try:
        resp = _client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": OPENAI_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_object"},
                "temperature": 0.2,
            },
        )
        resp.raise_for_status()
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
        data["source"] = f"openai:{OPENAI_MODEL}"
        data["based_on"] = based_on
        return data
    except Exception as e:
        return fallback_rca(incident["incident_type"], f"AI call failed: {e}", based_on)
