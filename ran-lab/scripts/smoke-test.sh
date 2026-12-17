#!/usr/bin/env bash
# End-to-end smoke test: core -> gNB NG setup -> UE registration -> user plane.
set -euo pipefail
cd "$(dirname "$0")/.."

./scripts/configure-network.sh
./scripts/start-core.sh
python3 -m controller.run --scenario scenarios/baseline.yaml
