#!/usr/bin/env bash
set -euo pipefail

driver_commit="b6411d673759740b5cf94f150937383dc2efeda6"
driver_repo="https://github.com/lwfinger/rtl8xxxu.git"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
kernel_release="$(uname -r)"
kernel_build="/lib/modules/${kernel_release}/build"
module_dir="/lib/modules/${kernel_release}/extra"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Ejecuta con sudo: sudo $0" >&2
  exit 1
fi

if [[ ! -e "$kernel_build/Makefile" ]]; then
  echo "Faltan los encabezados exactos para $kernel_release." >&2
  exit 1
fi

for command in git make gcc; do
  command -v "$command" >/dev/null || {
    echo "Falta el comando requerido: $command" >&2
    exit 1
  }
done

build_dir="$(mktemp -d /tmp/pap-rtl8xxxu.XXXXXX)"
trap 'rm -rf -- "$build_dir"' EXIT

git clone --quiet "$driver_repo" "$build_dir"
git -C "$build_dir" checkout --quiet "$driver_commit"
make -C "$build_dir" -j2

install -d -m 0755 "$module_dir"
install -m 0644 "$build_dir/rtl8xxxu_git.ko" "$module_dir/rtl8xxxu_git.ko"
install -m 0644 "$script_dir/pap-edimax-wifi.conf" /etc/modules-load.d/
depmod -a "$kernel_release"
modprobe mac80211
modprobe rtl8xxxu_git

echo "Controlador instalado para $kernel_release."
echo "Interfaces Wi-Fi disponibles:"
ip -brief link | grep -E 'wl|wlan' || true
