from pathlib import Path
import asyncio
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime, timezone

import html

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from app import metrics, notifier, store, tickets
from app.security import require_api_key, require_event_secret
from app.ai_classifier import classify_smart
from app.playbooks import PLAYBOOKS, effective_risk, execute_playbook, log_action, plan_playbook
from app.rca import generate_rca, similar_past


async def aging_loop():
    while True:
        await asyncio.sleep(60)
        try:
            await asyncio.to_thread(tickets.check_aging)
        except Exception as e:
            print(f"aging check error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init()
    task = asyncio.create_task(aging_loop())
    yield
    task.cancel()


app = FastAPI(title="AIOps DataOps", lifespan=lifespan)


class FailureEvent(BaseModel):
    dag_id: str
    task_id: str
    run_id: str
    log_text: str
    log_url: str | None = None


def find_incident(incident_id: int) -> dict:
    inc = store.get(incident_id)
    if not inc:
        raise HTTPException(status_code=404, detail="Incident not found")
    return inc


def process_incident(incident: dict):
    incident["rca"] = generate_rca(incident, similar_past(incident, store.list_all()))
    incident["rca_status"] = "done"
    log_action(incident, "system", "rca_generated", incident["rca"]["source"])
    print(f"RCA #{incident['id']} ready (source: {incident['rca']['source']})")
    risk = effective_risk(incident)
    notifier.incident_report(incident, risk)
    plan_playbook(incident)
    store.save(incident)
    print(f"PLAYBOOK #{incident['id']}: {incident['playbook']['name']} -> {incident['status']}")


@app.post("/events/failure", dependencies=[Depends(require_event_secret)])
def receive_failure(event: FailureEvent, background_tasks: BackgroundTasks):
    result, method = classify_smart(event.log_text)
    incident = {
        "detected_at": datetime.now(timezone.utc).isoformat(),
        "dag_id": event.dag_id,
        "task_id": event.task_id,
        "run_id": event.run_id,
        "log_url": event.log_url,
        "log_excerpt": event.log_text[-1500:],
        **asdict(result),
        "classified_by": method,
        "rca": None,
        "rca_status": "pending",
        "status": "detected",
        "audit": [],
    }
    incident["ticket"] = tickets.new_ticket(incident)
    store.create(incident)
    incident["ticket"]["key"] = f"INC-{incident['id']:04d}"
    log_action(incident, "system", "incident_detected", result.incident_type)
    t = incident["ticket"]
    log_action(incident, "system", "ticket_created", f"{t['key']} {t['priority']} owner={t['owner']} tag={t['bu_tag']}")
    log_action(incident, "system", "ack_sent", t["ack_sent_to"])
    print(f"INCIDENT #{incident['id']}: {result.incident_type} ({result.suggested_priority}) in {event.dag_id}.{event.task_id} -> ticket {t['key']}")
    background_tasks.add_task(process_incident, incident)
    return incident


@app.post("/incidents/{incident_id}/approve", dependencies=[Depends(require_api_key)])
def approve(incident_id: int, background_tasks: BackgroundTasks):
    inc = find_incident(incident_id)
    if inc["status"] != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Incident is '{inc['status']}', not awaiting approval")
    inc["status"] = "auto_recovering"
    log_action(inc, "human", "approved", inc["playbook"]["name"])
    background_tasks.add_task(execute_playbook, inc, "human-approved")
    return {"message": "Approved, playbook running", "id": incident_id}


@app.post("/incidents/{incident_id}/reject", dependencies=[Depends(require_api_key)])
def reject(incident_id: int):
    inc = find_incident(incident_id)
    if inc["status"] != "awaiting_approval":
        raise HTTPException(status_code=400, detail=f"Incident is '{inc['status']}', not awaiting approval")
    inc["status"] = "needs_manual_fix"
    log_action(inc, "human", "rejected", inc["playbook"]["name"])
    return {"message": "Rejected, marked for manual fix", "id": incident_id}


@app.get("/incidents")
def list_incidents():
    return store.list_all()


@app.get("/incidents/{incident_id}")
def get_incident(incident_id: int):
    return find_incident(incident_id)


@app.get("/tickets")
def list_tickets():
    return [tickets.view(i) for i in store.list_all() if i.get("ticket")]


@app.get("/tickets/aging")
def aging_tickets():
    open_ones = [tickets.view(i) for i in store.list_all() if i.get("ticket") and i["ticket"]["status"] == "open"]
    return sorted(open_ones, key=lambda t: t["age_minutes"], reverse=True)


@app.post("/tickets/check-aging", dependencies=[Depends(require_api_key)])
def run_aging_check():
    return {"newly_breached": tickets.check_aging()}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/incidents/{incident_id}/review", response_class=HTMLResponse)
def review_page(incident_id: int):
    inc = find_incident(incident_id)
    t = inc["ticket"]
    rca = inc.get("rca") or {}
    esc = html.escape
    fixes = "".join("<li>" + esc(f) + "</li>" for f in rca.get("suggested_fixes", []))
    rows = "".join(
        "<tr><td>" + esc(a["time"][11:19]) + "</td><td>" + esc(a["actor"]) + "</td><td>"
        + esc(a["action"]) + "</td><td>" + esc(a["detail"]) + "</td></tr>"
        for a in inc.get("audit", [])
    )
    buttons = ""
    if inc["status"] == "awaiting_approval":
        buttons = ("<p><button onclick=\"act('approve')\">Approve playbook</button> "
                   "<button onclick=\"act('reject')\">Reject</button></p>")
    page = (
        "<html><head><title>" + esc(t["key"]) + "</title><style>"
        "body{font-family:sans-serif;max-width:800px;margin:2em auto;padding:0 1em}"
        "td,th{border-bottom:1px solid #ddd;padding:4px 8px;text-align:left;font-size:13px}"
        "button{padding:8px 16px;font-size:15px;margin-right:8px}</style></head><body>"
        "<h2>" + esc(t["key"]) + " - " + esc(inc["incident_type"]) + "</h2>"
        "<p><b>Status:</b> " + esc(inc["status"]) + " | <b>Priority:</b> " + esc(t["priority"])
        + " | <b>Owner:</b> " + esc(t["owner"]) + "</p>"
        "<p><b>Playbook:</b> " + esc(inc["suggested_playbook"]) + "</p>"
        "<p><b>What happened:</b> " + esc(rca.get("summary", "")) + "</p>"
        "<h3>Suggested fixes</h3><ul>" + fixes + "</ul>" + buttons +
        "<h3>Audit trail</h3><table>" + rows + "</table>"
        "<script>const ID=" + str(incident_id) + ";"
        "async function act(a){let k=sessionStorage.getItem('aiops_key');if(!k){k=prompt('Enter the AIOps admin API key');if(!k)return;}const r=await fetch('/incidents/'+ID+'/'+a,{method:'POST',headers:{'X-API-Key':k}});if(r.status===401){sessionStorage.removeItem('aiops_key');alert('Wrong API key');return;}sessionStorage.setItem('aiops_key',k);"
        "const j=await r.json();alert(j.message||j.detail);location.reload();}</script>"
        "</body></html>"
    )
    return page


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(Path(__file__).parent / "static" / "dashboard.html")


@app.get("/metrics")
def get_metrics():
    return metrics.compute(store.list_all())


@app.post("/admin/archive-stale", dependencies=[Depends(require_api_key)])
def archive_stale(older_than_minutes: int = 60, confirm: bool = False):
    """Close unresolved incidents older than N minutes as stale test data. Dry run unless confirm=true."""
    now = datetime.now(timezone.utc)
    targets = []
    for inc in store.list_all():
        if inc.get("status") in ("recovered", "archived"):
            continue
        age = (now - datetime.fromisoformat(inc["detected_at"])).total_seconds() / 60
        if age >= older_than_minutes:
            targets.append(inc)
    if confirm:
        for inc in targets:
            inc["status"] = "archived"
            t = inc.get("ticket")
            if t and t["status"] == "open":
                t["status"] = "closed_stale"
                t["closed_at"] = now.isoformat()
            log_action(inc, "human", "archived", "closed as stale test data")
            store.save(inc)
    return {
        "dry_run": not confirm,
        "count": len(targets),
        "incidents": [{"id": i["id"], "type": i["incident_type"], "status": i["status"]} for i in targets],
    }
