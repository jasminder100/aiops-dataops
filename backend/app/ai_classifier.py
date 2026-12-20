import json
import os

import httpx

from app.classifier import TYPE_INFO, Classification, classify, core_error

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
MIN_CONFIDENCE = 0.6
LABELS = list(TYPE_INFO) + ["unknown"]

# Short timeout: Airflow's failure callback only waits about 5 seconds for us.
_client = httpx.Client(transport=httpx.HTTPTransport(retries=1), timeout=httpx.Timeout(4.0))

PROMPT = """You classify failures of data pipelines. Pick exactly one label for the error below.

Labels:
- credential_expiry: credentials, tokens, secrets or passwords are expired, invalid or rejected; authentication or authorization failures
- quota_exceeded: rate limits, throttling, or usage or capacity quotas on a service were hit
- cluster_down: a compute cluster, driver, executor or node is unreachable, terminated or lost
- schema_drift: the structure of the incoming data differs from what the pipeline expects (missing or renamed columns, changed column types)
- data_quality: the data values fail checks (nulls, duplicates, row counts, freshness, validation tests)
- bad_code: a programming error in the pipeline's own code
- unknown: anything else, or not enough information to be sure

Choose a specific label only if the error clearly fits it. When unsure, answer unknown.

Error line:
{error}

Surrounding log (may be empty):
{context}

Respond ONLY with JSON: {{"incident_type": "<label>", "confidence": <number between 0 and 1>}}"""


def ai_label(log_text: str):
    """Return (label, confidence) from the AI, or None if the call failed."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    error = core_error(log_text)[:500]
    context = log_text.strip()[-800:]
    try:
        resp = _client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": OPENAI_MODEL,
                "messages": [{"role": "user", "content": PROMPT.format(error=error, context=context)}],
                "response_format": {"type": "json_object"},
                "temperature": 0,
            },
        )
        resp.raise_for_status()
        data = json.loads(resp.json()["choices"][0]["message"]["content"])
        label = data.get("incident_type", "unknown")
        conf = max(0.0, min(1.0, float(data.get("confidence", 0))))
        return (label if label in LABELS else "unknown"), conf
    except Exception as e:
        print(f"AI classification failed: {e}")
        return None


def classify_smart(log_text: str):
    """Rules first; the AI only sees what the rules could not classify.
    Returns (Classification, method) where method is 'rules', 'ai' or 'rules-unknown'."""
    result = classify(log_text)
    if result.incident_type != "unknown":
        return result, "rules"
    ai = ai_label(log_text)
    if ai:
        label, conf = ai
        if label != "unknown" and conf >= MIN_CONFIDENCE:
            priority, playbook = TYPE_INFO[label]
            return Classification(label, round(conf, 2), priority, playbook), "ai"
    return result, "rules-unknown"
