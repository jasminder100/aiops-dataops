import json
from collections import defaultdict

from app.classifier import classify

# (log text, correct label). "unknown" means none of our known failure types.
SAMPLES = [
    # credential_expiry
    ("botocore.exceptions.ClientError: An error occurred (ExpiredToken) when calling the GetObject operation: The provided token has expired.", "credential_expiry"),
    ("azure.core.exceptions.ClientAuthenticationError: AADSTS7000222: The provided client secret keys are expired.", "credential_expiry"),
    ("HTTP 401 Unauthorized: invalid credentials for warehouse connection", "credential_expiry"),
    ("databricks.sdk.errors.Unauthorized: token is invalid or expired", "credential_expiry"),
    ("Login failed for user svc_etl. Reason: The password of the account has expired.", "credential_expiry"),
    # quota_exceeded
    ("google.api_core.exceptions.ResourceExhausted: 429 Quota exceeded for quota metric Read requests", "quota_exceeded"),
    ("botocore.exceptions.ClientError: ThrottlingException: Rate exceeded", "quota_exceeded"),
    ("HTTP 429 Too Many Requests - retry after 30s", "quota_exceeded"),
    ("Spark job failed: Exceeded maximum number of concurrent runs (quota: 10)", "quota_exceeded"),
    # cluster_down
    ("ResourceDoesNotExist: cluster 0412-xyz is in TERMINATED state", "cluster_down"),
    ("ConnectionRefusedError: [Errno 61] Connection refused to spark master at 10.0.1.5:7077", "cluster_down"),
    ("Cluster is unreachable: node heartbeat lost for 600s", "cluster_down"),
    ("ConnectionError: HTTPSConnectionPool host=adb-123.azuredatabricks.net Max retries exceeded", "cluster_down"),
    ("Spark driver node lost: executor heartbeat timed out", "cluster_down"),
    # schema_drift
    ("AnalysisException: cannot resolve customer_id given input columns: [order_id, amount]", "schema_drift"),
    ("pyspark.sql.utils.AnalysisException: Column region does not exist", "schema_drift"),
    ("SchemaMismatchError: expected 12 columns, found 11", "schema_drift"),
    ("Delta schema evolution error: A schema mismatch detected when writing to the Delta table", "schema_drift"),
    # data_quality
    ("DataQualityError: null rate 38% in column amount exceeds threshold of 5%", "data_quality"),
    ("Great Expectations validation failed: expect_column_values_to_not_be_null on email (12% unexpected)", "data_quality"),
    ("Row count check failed: expected at least 10000 rows, got 312 (threshold 10000)", "data_quality"),
    ("Duplicate primary keys detected in staging.orders: 4211 duplicates", "data_quality"),
    # bad_code (two of these contain keywords from other types on purpose)
    ("TypeError: unsupported operand type(s) for +: int and str in transform_orders.py line 42", "bad_code"),
    ("NameError: name df_orders is not defined", "bad_code"),
    ("ZeroDivisionError: division by zero in compute_margin()", "bad_code"),
    ("SyntaxError: invalid syntax (transform_orders.py, line 17)", "bad_code"),
    ("IndexError: list index out of range", "bad_code"),
    ("ValueError: invalid literal for int() with base 10: 4010", "bad_code"),
    ("TypeError: expected str, got NoneType while parsing quota_config", "bad_code"),
    # unknown (not one of our failure types)
    ("Disk full on worker node 7: No space left on device", "unknown"),
    ("java.lang.OutOfMemoryError: Java heap space", "unknown"),
    ("Task exceeded SLA timeout of 3600 seconds and was killed", "unknown"),
    ("FileNotFoundError: No such file: schema_v2/orders.csv", "unknown"),
]


def main():
    tp, fp, fn = defaultdict(int), defaultdict(int), defaultdict(int)
    wrong = []
    for text, truth in SAMPLES:
        pred = classify(text).incident_type
        if pred == truth:
            tp[truth] += 1
        else:
            fn[truth] += 1
            fp[pred] += 1
            wrong.append({"truth": truth, "predicted": pred, "log": text})

    labels = sorted({t for _, t in SAMPLES})
    correct = sum(tp.values())
    print(f"\nDetection accuracy: {correct}/{len(SAMPLES)} = {100 * correct / len(SAMPLES):.0f}%\n")
    print(f"{'type':20} {'precision':>10} {'recall':>8} {'f1':>6} {'samples':>8}")
    per_class = {}
    for lab in labels:
        p = tp[lab] / (tp[lab] + fp[lab]) if (tp[lab] + fp[lab]) else 0.0
        r = tp[lab] / (tp[lab] + fn[lab]) if (tp[lab] + fn[lab]) else 0.0
        f = 2 * p * r / (p + r) if (p + r) else 0.0
        n = tp[lab] + fn[lab]
        per_class[lab] = {"precision": round(p, 2), "recall": round(r, 2), "f1": round(f, 2), "samples": n}
        print(f"{lab:20} {p:10.2f} {r:8.2f} {f:6.2f} {n:8d}")

    print("\nMisclassified:")
    for w in wrong:
        print(f"  expected {w['truth']:18} got {w['predicted']:18} | {w['log'][:80]}")

    with open("evaluation/detection_results.json", "w") as fh:
        json.dump({"accuracy": round(correct / len(SAMPLES), 3), "total": len(SAMPLES),
                   "per_class": per_class, "misclassified": wrong}, fh, indent=2)
    print("\nSaved evaluation/detection_results.json")


if __name__ == "__main__":
    main()
