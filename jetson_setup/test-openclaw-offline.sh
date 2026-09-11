#!/usr/bin/env bash
set -euo pipefail

restore_route() {
  sudo -n ip route replace default via 10.42.0.1 dev eth0 metric 100
}
trap restore_route EXIT

# Keep the directly connected 10.42.0.0/24 route (and therefore SSH), but
# remove the only working route to the Internet for the duration of the test.
sudo -n ip route del default via 10.42.0.1 dev eth0

echo "DEFAULT_ROUTES_DURING_TEST"
ip route show default

if curl -4 -fsS --connect-timeout 2 --max-time 4 https://ollama.com >/dev/null 2>&1; then
  echo "ERROR: Internet was still reachable" >&2
  exit 1
fi
echo "INTERNET_UNREACHABLE=confirmed"

# shellcheck source=/dev/null
source "$HOME/.nvm/nvm.sh"
start_seconds=$(date +%s)
response=$(openclaw agent \
  --agent main \
  --session-id pap-offline-proof \
  --message "Responde exactamente: Prueba local superada" \
  --thinking off \
  --timeout 240)
elapsed_seconds=$(( $(date +%s) - start_seconds ))

echo "OPENCLAW_RESPONSE=$response"
echo "ELAPSED_SECONDS=$elapsed_seconds"
echo "OLLAMA_PROCESSOR"
ollama ps
