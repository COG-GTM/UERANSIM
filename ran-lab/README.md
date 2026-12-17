# ran-lab: single-VM 5G SA test harness

Open5GS 5G core + UERANSIM gNB/UE (this repo) + iperf3/ping workloads,
driven by a deterministic Python experiment controller with Optuna
black-box optimization.

The UE–gNB radio link is simulated over UDP (port 4997). This harness is
suitable for core behavior, signaling, traffic, reliability, orchestration,
and policy experiments — not SINR, beamforming, PRB scheduling, or RF
optimization.

## Layout

```
ran-lab/
├── config/
│   ├── open5gs/     # version-controlled copies of /etc/open5gs templates
│   └── ueransim/    # gnb.yaml + ue-template.yaml (namespace mode)
├── scenarios/       # baseline.yaml, attach_storm.yaml, impaired_transport.yaml
├── controller/      # runner, processes, provisioning, metrics, objective, optimize
├── scripts/         # bootstrap, configure-network, start/stop-core, smoke-test
└── results/         # one immutable directory per experiment run
```

## Setup

```bash
./scripts/bootstrap.sh          # packages, MongoDB 8.0, Open5GS (PPA), pip deps, UERANSIM build
./scripts/configure-network.sh  # ogstun, forwarding, NAT, rp_filter (idempotent)
```

## Run

```bash
cd ran-lab
python3 -m controller.run --scenario scenarios/baseline.yaml
python3 -m controller.optimize --trials 20 --max-ue 10
```

Each run writes `results/<experiment-id>/` with `scenario.yaml`,
`versions.json`, `result.json`, `objective.json`, per-UE UERANSIM logs,
iperf JSON, ping output, and Prometheus metrics scraped from the AMF/SMF
endpoints derived from `/etc/open5gs/*.yaml`.

## Notes

- UEs run with `useNamespace: true`; each PDU session's TUN lives in its own
  network namespace, which makes ping/iperf routing through the UPF
  unambiguous on a single host.
- Subscribers are provisioned idempotently into MongoDB using the document
  format pinned to upstream `misc/db/open5gs-dbctl` (v0.10.x).
- Transport impairment (delay/jitter/loss) is applied with `tc netem`
  scoped to the radio-link UDP port only.
- The objective score records each term individually
  (see `controller/objective.py`) so optimizer trade-offs stay visible.
