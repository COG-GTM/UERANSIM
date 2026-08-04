"""Traffic generation and metrics collection."""

import json
import re
import subprocess
import urllib.request
from pathlib import Path

import yaml

OPEN5GS_ETC = Path("/etc/open5gs")
IPERF_BASE_PORT = 5201
UPF_GATEWAY = "10.45.0.1"


def _netns(ns, cmd):
    return ["sudo", "ip", "netns", "exec", ns] + cmd


def run_ping(ns, count=10, target=UPF_GATEWAY):
    r = subprocess.run(_netns(ns, ["ping", "-c", str(count), "-i", "0.2", target]),
                       capture_output=True, text=True)
    out = r.stdout
    loss = 100.0
    m = re.search(r"(\d+(?:\.\d+)?)% packet loss", out)
    if m:
        loss = float(m.group(1))
    rtts = {}
    m = re.search(r"= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms", out)
    if m:
        rtts = {"min_ms": float(m.group(1)), "avg_ms": float(m.group(2)),
                "max_ms": float(m.group(3)), "mdev_ms": float(m.group(4))}
    return {"raw": out, "loss_percent": loss, **rtts}


def start_iperf_servers(count):
    procs = []
    for i in range(count):
        procs.append(subprocess.Popen(
            ["iperf3", "-s", "-B", UPF_GATEWAY, "-p", str(IPERF_BASE_PORT + i), "-1"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    return procs


def start_iperf_client(ns, index, duration_s, streams, target_mbps):
    cmd = ["iperf3", "-c", UPF_GATEWAY, "-p", str(IPERF_BASE_PORT + index),
           "-t", str(duration_s), "-P", str(streams), "-J"]
    if target_mbps:
        cmd += ["-b", f"{target_mbps}M"]
    return subprocess.Popen(_netns(ns, cmd), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)


def parse_iperf(stdout):
    try:
        data = json.loads(stdout)
        end = data["end"]
        return {
            "ok": "error" not in data,
            "throughput_mbps": end["sum_received"]["bits_per_second"] / 1e6,
            "retransmits": end["sum_sent"].get("retransmits"),
            "duration_s": end["sum_received"]["seconds"],
            "raw": data,
        }
    except (ValueError, KeyError):
        return {"ok": False, "throughput_mbps": 0.0, "retransmits": None,
                "duration_s": 0.0, "raw": stdout}


def metrics_endpoints():
    """Derive Prometheus metrics endpoints from the installed Open5GS YAML."""
    endpoints = {}
    for nf in ("amf", "smf"):
        path = OPEN5GS_ETC / f"{nf}.yaml"
        if not path.exists():
            continue
        cfg = yaml.safe_load(path.read_text())
        server = (cfg.get(nf, {}).get("metrics", {}) or {}).get("server", [])
        for s in server:
            addr, port = s.get("address"), s.get("port", 9090)
            if addr:
                endpoints[nf] = f"http://{addr}:{port}/metrics"
    return endpoints


def scrape_metrics():
    out = {}
    for nf, url in metrics_endpoints().items():
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                out[nf] = resp.read().decode()
        except OSError as e:
            out[nf] = f"ERROR: {e}"
    return out


def parse_counter(prom_text, name):
    for line in prom_text.splitlines():
        if line.startswith(name) and not line.startswith("#"):
            try:
                return float(line.split()[-1])
            except ValueError:
                pass
    return None
