"""Process lifecycle management for Open5GS, UERANSIM gNB and UEs."""

import os
import shutil
import subprocess
import time
from pathlib import Path

RAN_LAB_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = RAN_LAB_DIR.parent
BUILD_DIR = REPO_DIR / "build"

CORE_SERVICES = [
    "open5gs-nrfd", "open5gs-scpd", "open5gs-amfd", "open5gs-smfd",
    "open5gs-upfd", "open5gs-ausfd", "open5gs-udmd", "open5gs-udrd",
    "open5gs-pcfd", "open5gs-nssfd", "open5gs-bsfd",
]

GNB_READY_MARKER = "NG Setup procedure is successful"
UE_READY_MARKER = "is up in namespace"
RADIO_UDP_PORT = 4997


def _run(cmd, check=True, **kw):
    return subprocess.run(cmd, check=check, capture_output=True, text=True, **kw)


def start_core():
    _run(["sudo", "systemctl", "restart"] + CORE_SERVICES)


def stop_core():
    _run(["sudo", "systemctl", "stop"] + CORE_SERVICES, check=False)


def wait_core_health(timeout_s):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = _run(["systemctl", "is-active"] + CORE_SERVICES, check=False)
        states = r.stdout.split()
        if states and all(s == "active" for s in states):
            time.sleep(1.0)  # allow NF registration with NRF to settle
            return True
        time.sleep(0.5)
    return False


def _wait_for_marker(log_path, marker, timeout_s):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if log_path.exists() and marker in log_path.read_text(errors="replace"):
            return True
        time.sleep(0.2)
    return False


def start_gnb(config_path, log_path, timeout_s):
    log = open(log_path, "w")
    proc = subprocess.Popen(
        [str(BUILD_DIR / "nr-gnb"), "-c", str(config_path)],
        stdout=log, stderr=subprocess.STDOUT,
    )
    ok = _wait_for_marker(Path(log_path), GNB_READY_MARKER, timeout_s)
    return proc, ok


def start_ue(config_path, log_path):
    log = open(log_path, "w")
    return subprocess.Popen(
        ["sudo", str(BUILD_DIR / "nr-ue"), "-c", str(config_path)],
        stdout=log, stderr=subprocess.STDOUT,
    )


def wait_ue_ready(log_path, timeout_s):
    """Returns (ok, tun_ip, namespace, elapsed_seconds)."""
    start = time.time()
    ok = _wait_for_marker(Path(log_path), UE_READY_MARKER, timeout_s)
    elapsed = time.time() - start
    if not ok:
        return False, None, None, elapsed
    for line in Path(log_path).read_text(errors="replace").splitlines():
        if UE_READY_MARKER in line:
            # ... TUN interface[uesimtun0, 10.45.0.2] is up in namespace[ns-name].
            tun_ip = line.split("TUN interface[")[1].split("]")[0].split(", ")[1]
            ns = line.split("namespace[")[1].split("]")[0]
            return True, tun_ip, ns, elapsed
    return False, None, None, elapsed


def stop_processes(procs):
    for p in procs:
        if p.poll() is None:
            subprocess.run(["sudo", "kill", str(p.pid)], check=False,
                           capture_output=True)
    time.sleep(0.5)
    subprocess.run(["sudo", "pkill", "-x", "nr-ue"], check=False, capture_output=True)
    subprocess.run(["sudo", "pkill", "-x", "nr-gnb"], check=False, capture_output=True)


def cleanup_namespaces():
    r = _run(["ip", "netns", "list"], check=False)
    for line in r.stdout.splitlines():
        name = line.split()[0]
        if name.startswith("ueransim-"):
            _run(["sudo", "ip", "netns", "delete", name], check=False)


def apply_radio_impairment(delay_ms, jitter_ms, loss_percent, dev="lo"):
    """Apply netem to the simulated UE-gNB radio link (UDP port 4997) only."""
    clear_radio_impairment(dev)
    if not (delay_ms or jitter_ms or loss_percent):
        return
    netem = ["delay", f"{delay_ms}ms", f"{jitter_ms}ms"]
    if loss_percent:
        netem += ["loss", f"{loss_percent}%"]
    _run(["sudo", "tc", "qdisc", "add", "dev", dev, "root", "handle", "1:",
          "prio", "bands", "4", "priomap"] + ["3"] * 16)
    _run(["sudo", "tc", "qdisc", "add", "dev", dev, "parent", "1:4",
          "handle", "40:", "netem"] + netem)
    for direction in ("dport", "sport"):
        _run(["sudo", "tc", "filter", "add", "dev", dev, "protocol", "ip",
              "parent", "1:0", "prio", "1", "u32",
              "match", "ip", direction, str(RADIO_UDP_PORT), "0xffff",
              "flowid", "1:4"])


def clear_radio_impairment(dev="lo"):
    _run(["sudo", "tc", "qdisc", "del", "dev", dev, "root"], check=False)


def system_snapshot():
    with open("/proc/stat") as f:
        cpu = [int(x) for x in f.readline().split()[1:]]
    with open("/proc/meminfo") as f:
        mem = {}
        for line in f:
            k, v = line.split(":", 1)
            mem[k] = int(v.split()[0])
    return {"cpu_jiffies": cpu, "mem_available_kb": mem.get("MemAvailable"),
            "mem_total_kb": mem.get("MemTotal"), "ts": time.time()}


def cpu_usage_between(a, b):
    d = [y - x for x, y in zip(a["cpu_jiffies"], b["cpu_jiffies"])]
    total = sum(d)
    idle = d[3] + (d[4] if len(d) > 4 else 0)
    return (total - idle) / total if total else 0.0
