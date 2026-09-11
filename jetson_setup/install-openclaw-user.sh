#!/usr/bin/env bash
set -euo pipefail

export NVM_DIR="$HOME/.nvm"
nvm_installer=/tmp/nvm-official-install.sh

if [[ ! -s "$NVM_DIR/nvm.sh" ]]; then
  curl -fL --retry 3 --connect-timeout 15 \
    https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh \
    -o "$nvm_installer"
  bash -n "$nvm_installer"
  PROFILE="$HOME/.zshrc" bash "$nvm_installer"
fi

# shellcheck source=/dev/null
source "$NVM_DIR/nvm.sh"
nvm install 22.23.2
nvm alias default 22.23.2
nvm use 22.23.2

npm install -g openclaw@2026.3.24

echo "NODE"
node --version
echo "NPM"
npm --version
echo "OPENCLAW"
openclaw --version
