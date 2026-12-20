import csv
import json
from datetime import datetime
from pathlib import Path
from statistics import median

from app import metrics, store

HERE = Path(__file__).parent


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def p90(values):
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(0.9 * len(v)))]


def t(s):
    return datetime.fromisoformat(s)


def read_seconds(path):
    if not path.exists():
        return []
    return [float(r["seconds"]) for r in csv.DictReader(path.open()) if r.get("seconds")]


def main():
    all_inc = store.list_all()
    inc = [i for i in all_inc if i.get("status") != "archived"]
    m = metrics.compute(inc)

    ran = [i for i in inc if any(a["action"] == "playbook_started" for a in i.get("audit", []))]
    rerun_ran = [i for i in ran if any(a["action"] == "pipeline_rerun_started" for a in i["audit"])]
    rerun_ok = [i for i in rerun_ran if i["status"] == "recovered"]
    mitigation_only = [i for i in ran if i not in rerun_ran]
    waiting = [i for i in inc if i["status"] == "awaiting_approval"]

    repairs = [p["repair_seconds"] for p in m["per_incident"] if p["repair_seconds"] is not None]
    mttrs = [p["mttr_seconds"] for p in m["per_incident"] if p["mttr_seconds"] is not None]
    auto_mttrs = [p["mttr_seconds"] for p in m["per_incident"] if not p["human_approved"] and p["mttr_seconds"] is not None]
    auto_med = round(median(auto_mttrs), 1) if auto_mttrs else None

    tix = [i["ticket"] for i in inc if i.get("ticket")]
    acks = [(t(x["acknowledged_at"]) - t(x["created_at"])).total_seconds() for x in tix if x.get("acknowledged_at")]
    breached = [x for x in tix if x.get("breached")]
    escalated = [x for x in tix if x.get("escalation_level", 0) > 0]
    resolved = [x for x in tix if x["status"] == "resolved"]

    by_method = {}
    for i in inc:
        k = i.get("classified_by", "rules (before this field existed)")
        by_method[k] = by_method.get(k, 0) + 1

    print("\n=== SYSTEM EVALUATION ===")
    print(f"Incidents analysed (archived test noise excluded): {len(inc)}")
    print("\nAutomation quality")
    print(f"  Playbooks that re-run the pipeline: {len(rerun_ran)} run, {len(rerun_ok)} recovered = {pct(len(rerun_ok), len(rerun_ran))} success")
    print(f"  Mitigation-only playbooks (pause/notify): {len(mitigation_only)} run")
    print(f"  Waiting for a human right now: {len(waiting)}")
    print(f"  Fixed with no human: {m['auto_fixed']} of {m['recovered']} recovered ({pct(m['auto_fixed'], m['recovered'])})")
    print("\nSpeed of recovery")
    print(f"  Repair time (system acting): median {m['median_repair_seconds']}s, p90 {p90(repairs)}s")
    print(f"  MTTR with no human involved: median {auto_med if auto_med is not None else 'n/a'}s")
    print(f"  MTTR incl. waiting for approval: median {m['median_mttr_seconds']}s, p90 {p90(mttrs)}s")
    print("\nTicket flow")
    print(f"  Tickets: {len(tix)} | resolved {len(resolved)} | breached SLA {len(breached)} | auto-escalated {len(escalated)}")
    print(f"  Acknowledgement time: median {round(median(acks), 1) if acks else 'n/a'}s (simulated email, sent at ticket creation)")
    print(f"\nHow incidents were classified: {by_method}")

    out = {
        "incidents": len(inc),
        "playbook_rerun_success": {"run": len(rerun_ran), "recovered": len(rerun_ok)},
        "fixed_without_human": m["auto_fixed"], "recovered": m["recovered"],
        "median_repair_seconds": m["median_repair_seconds"], "p90_repair_seconds": p90(repairs),
        "median_mttr_seconds": m["median_mttr_seconds"], "p90_mttr_seconds": p90(mttrs),
        "tickets": len(tix), "sla_breached": len(breached), "escalated": len(escalated),
        "classified_by": by_method,
    }

    rec = read_seconds(HERE / "manual_baseline.csv")
    if rec:
        mb = median(rec)
        print(f"\nRecovery only: manual vs automated ({len(rec)} timed manual recoveries)")
        print(f"  Manual median: {mb:.0f}s | Automated MTTR median (no human): {auto_med}s")
        out["manual_recovery_median_seconds"] = mb

    full = read_seconds(HERE / "manual_full_handling.csv")
    if full:
        fm = median(full)
        print(f"\nFull incident handling (recover + ticket + notify), {len(full)} manual rounds")
        print(f"  Manual median: {fm:.0f}s | Automated (system does all of it): {auto_med}s")
        if auto_med:
            print(f"  Speed-up: about {fm / auto_med:.1f}x")
        out["manual_full_handling_median_seconds"] = fm
    else:
        print("\nFull incident handling: no data yet (evaluation/manual_full_handling.csv)")

    Path("evaluation/results_system.json").write_text(json.dumps(out, indent=2))
    print("\nSaved evaluation/results_system.json")


if __name__ == "__main__":
    main()
