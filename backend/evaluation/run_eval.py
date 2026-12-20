import json
from collections import defaultdict

from app.classifier import classify
from evaluation.detection import SAMPLES
from evaluation.holdout import HOLDOUT


def score(name, samples):
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    wrong = []
    for text, truth in samples:
        pred = classify(text).incident_type
        if pred == truth:
            tp[truth] += 1
        else:
            fn[truth] += 1
            fp[pred] += 1
            wrong.append({"truth": truth, "predicted": pred, "log": text})
    correct = sum(tp.values())
    print(f"\n=== {name}: {correct}/{len(samples)} = {100 * correct / len(samples):.0f}% ===")
    print(f"{'type':20} {'precision':>10} {'recall':>8} {'samples':>8}")
    f1s = []
    for lab in sorted({t for _, t in samples}):
        p = tp[lab] / (tp[lab] + fp[lab]) if (tp[lab] + fp[lab]) else 0.0
        r = tp[lab] / (tp[lab] + fn[lab]) if (tp[lab] + fn[lab]) else 0.0
        f1s.append(2 * p * r / (p + r) if (p + r) else 0.0)
        print(f"{lab:20} {p:10.2f} {r:8.2f} {tp[lab] + fn[lab]:8d}")
    print(f"macro F1: {sum(f1s) / len(f1s):.2f}")
    print("Misclassified:")
    for w in wrong:
        print(f"  expected {w['truth']:18} got {w['predicted']:18} | {w['log'][:70]}")
    return {"accuracy": round(correct / len(samples), 3), "total": len(samples), "misclassified": wrong}


if __name__ == "__main__":
    out = {"dev_set": score("Dev set (the 33 we tuned on)", SAMPLES),
           "holdout_set": score("Hold-out set (not tuned on)", HOLDOUT)}
    with open("evaluation/results_rules_v2.json", "w") as fh:
        json.dump(out, fh, indent=2)
    print("\nSaved evaluation/results_rules_v2.json")
