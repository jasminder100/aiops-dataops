from app.classifier import classify
from evaluation.detection import SAMPLES
from evaluation.holdout import HOLDOUT


def accuracy(samples):
    return sum(classify(t).incident_type == truth for t, truth in samples) / len(samples)


def test_dev_set_is_fully_correct():
    assert accuracy(SAMPLES) == 1.0


def test_holdout_does_not_regress():
    # rules only; the AI fallback lifts this further in production
    assert accuracy(HOLDOUT) >= 0.6


def test_code_error_beats_keywords():
    assert classify("TypeError: expected str, got NoneType while parsing quota_config").incident_type == "bad_code"


def test_error_code_must_be_a_whole_number():
    assert classify("ValueError: invalid literal for int() with base 10: 4010").incident_type == "bad_code"


def test_simulator_tag_is_ignored():
    log = "Traceback...\nRuntimeError: [cluster_down] Disk full on worker node 7"
    assert classify(log).incident_type == "unknown"


def test_priorities():
    assert classify("ConnectionError: cluster is TERMINATED").suggested_priority == "P1"
