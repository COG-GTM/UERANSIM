"""Deterministic experiment state machine.

RESET -> RENDER CONFIGURATION -> START CORE -> WAIT FOR CORE HEALTH
-> START gNB -> WAIT FOR NG SETUP -> START UE(s)
-> WAIT FOR REGISTRATION + PDU SESSION -> RUN TRAFFIC -> COLLECT METRICS
-> STOP PROCESSES -> WRITE IMMUTABLE RESULT
"""

import argparse
import json
import platform
import subprocess
import sys
import time
import uuid
from pathlib import Path

import yaml

from . import metrics, objective, processes, provisioning

RAN_LAB_DIR = processes.RAN_LAB_DIR
GNB_CONFIG = RAN_LAB_DIR / "config" / "ueransim" / "gnb.yaml"
UE_TEMPLATE = RAN_LAB_DIR / "config" / "ueransim" / "ue-template.yaml"
RESULTS_DIR = RAN_LAB_DIR / "results"


class ExperimentError(Exception):
    def __init__(self, phase, message):
        super().__init__(f"[{phase}] {message}")
        self.phase = phase


def _git_describe(path):
    def run(*args):
        return subprocess.run(["git", "-C", str(path)] + list(args),
                              capture_output=True, text=True).stdout.strip()
    return {"commit": run("rev-parse", "HEAD"),
            "describe": run("describe", "--tags", "--always")}


def collect_versions():
    open5gs_ver = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "open5gs"],
                                 capture_output=True, text=True).stdout.strip()
    return {
        "ueransim_git": _git_describe(processes.REPO_DIR),
        "open5gs_package": open5gs_ver,
        "kernel": platform.release(),
        "python": platform.python_version(),
        "cpu_count": __import__("os").cpu_count(),
    }


def run_experiment(scenario, results_root=RESULTS_DIR):
    experiment_id = f"{scenario['name']}-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    out = Path(results_root) / experiment_id
    out.mkdir(parents=True)
    (out / "scenario.yaml").write_text(yaml.safe_dump(scenario, sort_keys=False))
    (out / "versions.json").write_text(json.dumps(collect_versions(), indent=2))

    ue_count = scenario["ue"]["count"]
    stagger_s = scenario["ue"]["attach_stagger_ms"] / 1000.0
    imp = scenario["transport_impairment"]
    timeouts = scenario["timeouts"]

    result = {
        "experiment_id": experiment_id,
        "scenario": scenario["name"],
        "phases": {},
        "ue": {"count": ue_count, "registered": 0, "pdu_sessions": 0,
               "registration_seconds": []},
        "traffic": {"per_ue": []},
        "ping": {"per_ue": []},
        "system": {"cpu_usage": 0.0},
        "success": False,
        "error": None,
    }
    procs = []
    iperf_servers = []
    phase_start = time.time()

    def mark(phase):
        nonlocal phase_start
        result["phases"][phase] = round(time.time() - phase_start, 3)
        phase_start = time.time()

    try:
        # RESET
        processes.stop_processes([])
        processes.cleanup_namespaces()
        processes.clear_radio_impairment()
        mark("reset")

        # RENDER CONFIGURATION
        provisioning.provision_subscribers(ue_count)
        ue_configs = provisioning.render_ue_configs(UE_TEMPLATE, out / "ue-configs",
                                                    ue_count)
        processes.apply_radio_impairment(imp["delay_ms"], imp["jitter_ms"],
                                         imp["loss_percent"])
        mark("render")

        # START CORE + WAIT FOR CORE HEALTH
        processes.start_core()
        if not processes.wait_core_health(timeouts["core_ready_seconds"]):
            raise ExperimentError("core", "core functions did not become healthy")
        mark("core_ready")

        # START gNB + WAIT FOR NG SETUP
        gnb_proc, ok = processes.start_gnb(GNB_CONFIG, out / "ueransim-gnb.log",
                                           timeouts["gnb_ready_seconds"])
        procs.append(gnb_proc)
        if not ok:
            raise ExperimentError("gnb", "NG Setup did not complete")
        mark("ng_setup")

        # START UE(s) + WAIT FOR REGISTRATION + PDU SESSION
        ue_states = []
        for i, cfg in enumerate(ue_configs):
            if i and stagger_s:
                time.sleep(stagger_s)
            procs.append(processes.start_ue(cfg, out / f"ueransim-ue-{i:03d}.log"))
        for i in range(ue_count):
            ok, tun_ip, ns, elapsed = processes.wait_ue_ready(
                out / f"ueransim-ue-{i:03d}.log",
                timeouts["ue_registration_seconds"])
            ue_states.append({"index": i, "ok": ok, "tun_ip": tun_ip, "ns": ns})
            if ok:
                result["ue"]["registered"] += 1
                result["ue"]["pdu_sessions"] += 1
                result["ue"]["registration_seconds"].append(round(elapsed, 3))
        if result["ue"]["registered"] == 0:
            raise ExperimentError("ue", "no UE completed registration")
        mark("ue_ready")

        # RUN TRAFFIC
        traffic = scenario["traffic"]
        sys_before = processes.system_snapshot()
        ready = [u for u in ue_states if u["ok"]]
        iperf_servers = metrics.start_iperf_servers(len(ready))
        time.sleep(0.5)
        clients = [
            (u, metrics.start_iperf_client(u["ns"], j,
                                           traffic["duration_seconds"],
                                           traffic["parallel_streams"],
                                           traffic["target_mbps"]))
            for j, u in enumerate(ready)
        ]
        for u in ready:
            result["ping"]["per_ue"].append(
                {"ue": u["index"], **metrics.run_ping(u["ns"])})
        for u, client in clients:
            try:
                stdout, _ = client.communicate(
                    timeout=traffic["duration_seconds"] + 30)
            except subprocess.TimeoutExpired:
                subprocess.run(["sudo", "kill", "-9", str(client.pid)],
                               check=False, capture_output=True)
                stdout = "TIMEOUT: iperf3 client did not complete"
            parsed = metrics.parse_iperf(stdout)
            result["traffic"]["per_ue"].append({"ue": u["index"], **{
                k: v for k, v in parsed.items() if k != "raw"}})
            (out / f"iperf-ue-{u['index']:03d}.json").write_text(
                json.dumps(parsed["raw"], indent=2) if isinstance(parsed["raw"], dict)
                else parsed["raw"])
        sys_after = processes.system_snapshot()
        result["system"]["cpu_usage"] = round(
            processes.cpu_usage_between(sys_before, sys_after), 4)
        result["system"]["mem_available_kb"] = sys_after["mem_available_kb"]
        mark("traffic")

        # COLLECT METRICS
        (out / "metrics.json").write_text(json.dumps(metrics.scrape_metrics(),
                                                     indent=2))
        (out / "ping.txt").write_text("\n".join(
            p.pop("raw", "") for p in result["ping"]["per_ue"]))
        mark("metrics")
        result["success"] = True
    except ExperimentError as e:
        result["error"] = str(e)
    except Exception as e:  # noqa: BLE001 - runs must always produce a result
        result["error"] = f"[unexpected] {type(e).__name__}: {e}"
    finally:
        # STOP PROCESSES
        processes.stop_processes(procs)
        for s in iperf_servers:
            if s.poll() is None:
                s.kill()
        processes.cleanup_namespaces()
        processes.clear_radio_impairment()
        # WRITE IMMUTABLE RESULT
        (out / "result.json").write_text(json.dumps(result, indent=2))
        (out / "objective.json").write_text(
            json.dumps(objective.calculate_score(result), indent=2))
    return result, out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run one ran-lab experiment")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--results-dir", default=str(RESULTS_DIR))
    args = parser.parse_args(argv)

    scenario = yaml.safe_load(Path(args.scenario).read_text())
    result, out = run_experiment(scenario, args.results_dir)
    score = json.loads((out / "objective.json").read_text())
    print(json.dumps({"experiment_id": result["experiment_id"],
                      "success": result["success"],
                      "error": result["error"],
                      "score": score["score"],
                      "terms": score["terms"],
                      "results_dir": str(out)}, indent=2))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
