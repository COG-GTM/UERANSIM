#!/usr/bin/env bash
# Idempotent UE data-network setup: ogstun, forwarding, NAT, rp_filter.
set -euo pipefail

sudo ip tuntap add name ogstun mode tun 2>/dev/null || true
sudo ip addr replace 10.45.0.1/16 dev ogstun
sudo ip link set ogstun up

sudo sysctl -qw net.ipv4.ip_forward=1
sudo sysctl -qw net.ipv4.conf.all.rp_filter=0 \
               net.ipv4.conf.default.rp_filter=0
sudo sysctl -qw net.ipv4.conf.ogstun.rp_filter=0 || true

sudo iptables -t nat -C POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE 2>/dev/null ||
  sudo iptables -t nat -A POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE

# Docker sets the FORWARD policy to DROP; explicitly allow the UE subnet.
sudo iptables -C FORWARD -s 10.45.0.0/16 -j ACCEPT 2>/dev/null ||
  sudo iptables -I FORWARD 1 -s 10.45.0.0/16 -j ACCEPT
sudo iptables -C FORWARD -d 10.45.0.0/16 -j ACCEPT 2>/dev/null ||
  sudo iptables -I FORWARD 1 -d 10.45.0.0/16 -j ACCEPT

echo "network configured"
