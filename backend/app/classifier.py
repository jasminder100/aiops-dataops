import re
from dataclasses import dataclass


@dataclass
class Classification:
    incident_type: str
    confidence: float
    suggested_priority: str
    suggested_playbook: str


# incident type -> (priority, playbook)
TYPE_INFO = {
    "credential_expiry": ("P2", "rotate_secret_with_approval"),
    "quota_exceeded": ("P3", "retry_with_backoff"),
    "cluster_down": ("P1", "restart_cluster"),
    "schema_drift": ("P2", "notify_owner_and_pause"),
    "data_quality": ("P2", "quarantine_data_and_notify"),
    "bad_code": ("P3", "rollback_last_deploy"),
}

# A plain Python error at the start of the message means a code bug,
# even if the message mentions words like "quota" or "schema".
CODE_ERRORS = re.compile(
    r"^(?:[\w.]+\.)?(typeerror|nameerror|zerodivisionerror|indexerror|valueerror|"
    r"syntaxerror|attributeerror|importerror|modulenotfounderror|unboundlocalerror|indentationerror)\b"
)

# Checked in order; the first match wins. Applied to the lowercased error line.
RULES = [
    ("credential_expiry",
     r"expiredtoken|token (has )?expired|(secret|password|credential|token|key|certificate)s?\b.{0,40}\bexpired"
     r"|\bexpired\b.{0,40}(secret|password|credential|token)|authenticationerror|authentication error"
     r"|aadsts\d+|\b401\b|unauthori[sz]ed|invalid (credentials|token|client secret)|login failed"),
    ("quota_exceeded",
     r"quotaexceeded|quota (exceeded|limit|reached)|exceeded.{0,30}quota|resourceexhausted|throttl"
     r"|rate (limit )?exceeded|\b429\b|too many requests|exceeded maximum number of concurrent"),
    ("cluster_down",
     r"cluster.{0,60}(terminated|unreachable|is down|not reachable|not running|stopped)|terminated state"
     r"|connection ?refused|heartbeat (lost|timed out)|(node|driver|executor|worker).{0,30}(lost|unreachable)"
     r"|could not connect to (the )?(compute )?cluster|(databricks|spark|cluster).{0,120}max retries exceeded"
     r"|max retries exceeded.{0,120}(databricks|spark|cluster)|spark master"),
    ("schema_drift",
     r"schemamismatch|schema (mismatch|drift|evolution|change)|cannot resolve .{0,80} given input columns"
     r"|column .{0,60}(does not exist|not found)|expected \d+ columns"),
    ("data_quality",
     r"dataqualityerror|data quality|null rate|great expectations|expect_column|row count (check )?failed"
     r"|duplicate (primary )?keys?|\bduplicates\b|exceeds (the )?threshold|threshold of \d|failed validation"),
]


def core_error(log_text: str) -> str:
    """The real error is the last line of a traceback. Drop Airflow's
    'RuntimeError: [tag]' wrapper so the simulator's tag is never used."""
    lines = [l.strip() for l in log_text.strip().splitlines() if l.strip()]
    if not lines:
        return ""
    return re.sub(r"^runtimeerror:\s*(\[[a-z_]+\]\s*)?", "", lines[-1], flags=re.IGNORECASE)


def _make(incident_type: str) -> Classification:
    priority, playbook = TYPE_INFO[incident_type]
    return Classification(incident_type, 0.9, priority, playbook)


def classify(log_text: str) -> Classification:
    msg = core_error(log_text).lower()
    if CODE_ERRORS.match(msg):
        return _make("bad_code")
    for incident_type, pattern in RULES:
        if re.search(pattern, msg):
            return _make(incident_type)
    return Classification("unknown", 0.3, "P3", "manual_review")
