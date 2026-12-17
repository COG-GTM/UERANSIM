"""Objective score for experiments.

score = normalized_throughput
        - 2 * registration_failure_rate
        - 2 * session_failure_rate
        - 0.5 * normalized_p95_latency
        - 0.25 * normalized_cpu_usage

Individual terms are stored alongside the combined score so optimizer
behavior stays interpretable.
"""

THROUGHPUT_NORM_MBPS = 500.0
LATENCY_NORM_MS = 50.0


def calculate_score(result):
    ue = result["ue"]
    total = ue["count"]
    reg_fail = (total - ue["registered"]) / total if total else 1.0
    sess_fail = (total - ue["pdu_sessions"]) / total if total else 1.0

    thr = sum(t.get("throughput_mbps", 0.0) for t in result["traffic"]["per_ue"])
    norm_thr = min(thr / THROUGHPUT_NORM_MBPS, 1.0)

    lat = [p.get("max_ms") for p in result["ping"]["per_ue"] if p.get("max_ms")]
    p95 = max(lat) if lat else LATENCY_NORM_MS
    norm_lat = min(p95 / LATENCY_NORM_MS, 1.0)

    cpu = result["system"]["cpu_usage"]

    terms = {
        "normalized_throughput": norm_thr,
        "registration_failure_rate": reg_fail,
        "session_failure_rate": sess_fail,
        "normalized_p95_latency": norm_lat,
        "normalized_cpu_usage": cpu,
    }
    score = (norm_thr - 2 * reg_fail - 2 * sess_fail
             - 0.5 * norm_lat - 0.25 * cpu)
    return {"score": score, "terms": terms}
