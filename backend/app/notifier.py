import os

import httpx

PRIORITY_ICON = {"P1": "🔴", "P2": "🟠", "P3": "🟡", "P4": "🔵"}


def _base() -> str:
    return os.getenv("BASE_URL", "http://localhost:8010")


def _post(text: str, blocks: list | None = None):
    url = os.getenv("SLACK_WEBHOOK_URL")
    if not url:
        print(f"[slack not configured] {text}")
        return
    try:
        if blocks:
            r = httpx.post(url, json={"text": text, "blocks": blocks}, timeout=8)
            if r.status_code == 200:
                return
            print(f"Slack rejected the rich message ({r.status_code}: {r.text[:100]}), sending plain text")
        r = httpx.post(url, json={"text": text}, timeout=8)
        if r.status_code != 200:
            print(f"Slack error {r.status_code}: {r.text[:100]}")
    except Exception as e:
        print(f"Slack send failed: {e}")


def _md(text: str) -> dict:
    return {"type": "mrkdwn", "text": text[:2900]}


def incident_report(incident: dict, risk: str):
    t = incident["ticket"]
    rca = incident.get("rca") or {}
    icon = PRIORITY_ICON.get(t["priority"], "⚪")
    pb = incident["suggested_playbook"]
    review = f"{_base()}/incidents/{incident['id']}/review"
    fixes = "\n".join(f"• {f}" for f in rca.get("suggested_fixes", [])[:3]) or "None"
    blast = ", ".join(t["blast_radius"]) or "none known"
    if risk == "safe":
        action = f"Playbook `{pb}` is safe and is running automatically."
    else:
        action = f"Playbook `{pb}` is risky and needs a human decision."

    title = f"{icon} {t['priority']} {t['key']}: {incident['incident_type']} in {incident['dag_id']}.{incident['task_id']}"
    buttons = [{
        "type": "button",
        "text": {"type": "plain_text", "text": "Review / Approve" if risk != "safe" else "View incident"},
        "url": review,
        "style": "primary",
    }]
    if incident.get("log_url"):
        buttons.append({"type": "button", "text": {"type": "plain_text", "text": "Airflow logs"}, "url": incident["log_url"]})

    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": title[:150]}},
        {"type": "section", "fields": [
            _md(f"*Owner*\n{t['owner']}"),
            _md(f"*Team tag*\n{t['bu_tag']}"),
            _md(f"*SLA due (UTC)*\n{t['sla_due_at'][:16].replace('T', ' ')}"),
            _md(f"*Blast radius*\n{blast}"),
        ]},
        {"type": "section", "text": _md(f"*What happened*\n{rca.get('summary', '(no RCA available)')}")},
        {"type": "section", "text": _md(f"*Suggested fixes*\n{fixes}")},
        {"type": "section", "text": _md(action)},
        {"type": "actions", "elements": buttons},
    ]
    plain = f"{title}\n{rca.get('summary', '')}\nReview: {review}"
    _post(plain, blocks)


def recovered(incident: dict):
    t = incident["ticket"]
    _post(f"✅ {t['key']} recovered: {incident['incident_type']} in {incident['dag_id']}. "
          f"Pipeline re-run succeeded. MTTR {incident.get('mttr_seconds')}s.")


def sla_breach(incident: dict):
    t = incident["ticket"]
    _post(f"🚨 SLA BREACH {t['key']}: still open past its SLA, escalated to {t['priority']}. "
          f"Owner: {t['owner']}. Review: {_base()}/incidents/{incident['id']}/review")
