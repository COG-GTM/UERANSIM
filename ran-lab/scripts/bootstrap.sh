#!/usr/bin/env bash
# One-time host setup: packages, MongoDB 8.0, Open5GS (packages), Python deps.
set -euo pipefail

sudo apt-get update
sudo apt-get install -y \
  build-essential cmake git \
  libsctp-dev lksctp-tools iproute2 iptables \
  tcpdump iperf3 jq curl \
  python3 python3-venv python3-pip

if ! command -v mongod >/dev/null; then
  curl -fsSL https://pgp.mongodb.com/server-8.0.asc |
    sudo gpg --dearmor -o /usr/share/keyrings/mongodb-server-8.0.gpg
  echo "deb [ arch=amd64,arm64 signed-by=/usr/share/keyrings/mongodb-server-8.0.gpg ] https://repo.mongodb.org/apt/ubuntu $(lsb_release -cs)/mongodb-org/8.0 multiverse" |
    sudo tee /etc/apt/sources.list.d/mongodb-org-8.0.list
  sudo apt-get update
  sudo apt-get install -y mongodb-org
fi
sudo systemctl enable --now mongod

if ! command -v open5gs-amfd >/dev/null; then
  sudo add-apt-repository -y ppa:open5gs/latest
  sudo apt-get update
  sudo apt-get install -y open5gs
fi

pip3 install optuna pyyaml pymongo

# Build UERANSIM (repo root)
make -C "$(dirname "$0")/../.." -j"$(nproc)"

"$(dirname "$0")/configure-network.sh"
echo "bootstrap complete"
