import json
import os
from collections import defaultdict
from pathlib import Path


def load_env():
    p = Path(__file__).resolve().parent.parent / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


load_env()

from app.ai_classifier import classify_smart  # noqa: E402
from app.classifier import classify  # noqa: E402
from evaluation.detection import SAMPLES  # noqa: E402
from evaluation.holdout import HOLDOUT  # noqa: E402


def score(name, samples, use_ai):
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    wrong, ai_calls, ai_used = [], 0, 0
    for text, truth in samples:
        if use_ai:
            result, method = classify_smart(text)
            if classify(text).incident_type == "unknown":
                ai_calls += 1
            if method == "ai":
                ai_used += 1
            pred = result.incident_type
        else:
            pred = classify(text).incident_type
        if pred == truth:
            tp[truth] += 1
        else:
            fn[truth] += 1
            fp[pred] += 1
            wrong.append({"truth": truth, "predicted": pred, "log": text})
    correct = sum(tp.values())
    acc = correct / len(samples)
    f1s = []
    for lab in sorted({t for _, t in samples}):
        p = tp[lab] / (tp[lab] + fp[lab]) if (tp[lab] + fp[lab]) else 0.0
        r = tp[lab] / (tp[lab] + fn[lab]) if (tp[lab] + fn[lab]) else 0.0
        f1s.append(2 * p * r / (p + r) if (p + r) else 0.0)
    macro = sum(f1s) / len(f1s)
    extra = f" | AI consulted {ai_calls}x, AI answer used {ai_used}x" if use_ai else ""
    print(f"{name:38} accuracy {correct}/{len(samples)} = {100 * acc:3.0f}%   macro F1 {macro:.2f}{extra}")
    return {"accuracy": round(acc, 3), "macro_f1": round(macro, 2), "misclassified": wrong}


if __name__ == "__main__":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY not found in backend/.env")
    print()
    out = {
        "holdout_rules_only": score("Hold-out: rules only", HOLDOUT, False),
        "holdout_rules_plus_ai": score("Hold-out: rules + AI fallback", HOLDOUT, True),
        "dev_rules_only": score("Dev set: rules only", SAMPLES, False),
        "dev_rules_plus_ai": score("Dev set: rules + AI fallback", SAMPLES, True),
    }
    print("\nStill misclassified on the hold-out set with rules + AI:")
    for w in out["holdout_rules_plus_ai"]["misclassified"]:
        print(f"  expected {w['truth']:18} got {w['predicted']:18} | {w['log'][:70]}")
    with open("evaluation/results_ai_v3.json", "w") as fh:
        json.dump(out, fh, indent=2)
    print("\nSaved evaluation/results_ai_v3.json")
