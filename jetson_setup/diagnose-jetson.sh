#!/bin/bash
set -u

section() {
  printf '\n===== %s =====\n' "$1"
}

section "IDENTITY"
id
hostnamectl 2>/dev/null || hostname

section "OS AND KERNEL"
cat /etc/os-release
uname -a
dpkg-query -W nvidia-l4t-core nvidia-jetpack 2>/dev/null || true

section "CPU AND ARCH"
uname -m
lscpu | sed -n '1,30p'

section "MEMORY"
free -h
swapon --show || true

section "STORAGE"
df -hT /
lsblk -o NAME,SIZE,FSTYPE,MOUNTPOINTS,MODEL

section "NVIDIA AND CUDA"
command -v nvidia-smi || true
nvidia-smi 2>/dev/null || true
command -v nvcc || true
nvcc --version 2>/dev/null || true
ls -ld /usr/local/cuda* 2>/dev/null || true
cat /etc/nv_tegra_release 2>/dev/null || true

section "CONTAINERS"
command -v docker || true
docker --version 2>/dev/null || true
docker info 2>/dev/null | sed -n '1,80p' || true
command -v podman || true

section "LANGUAGE RUNTIMES"
python3 --version 2>/dev/null || true
node --version 2>/dev/null || true
npm --version 2>/dev/null || true

section "OLLAMA"
command -v ollama || true
ollama --version 2>/dev/null || true
systemctl is-enabled ollama 2>/dev/null || true
systemctl is-active ollama 2>/dev/null || true
ollama list 2>/dev/null || true

section "OPENCLAW SEARCH"
find /home/ulisex /opt /usr/local -maxdepth 4 \
  \( -iname '*openclaw*' -o -iname '*open-claw*' \) 2>/dev/null | sed -n '1,120p'

section "NETWORK"
ip -br address
ip route
getent hosts ollama.com 2>/dev/null || true
curl -fsSIL --max-time 10 https://ollama.com 2>&1 | sed -n '1,12p' || true

section "APT SOURCES"
grep -RhsE '^[[:space:]]*deb ' /etc/apt/sources.list /etc/apt/sources.list.d 2>/dev/null | sed -n '1,160p'

section "CLOCK"
timedatectl 2>/dev/null || date
