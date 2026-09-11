#!/bin/zsh
set -eu

PUBLIC_KEY="$HOME/.ssh/id_ed25519_jetson_pap.pub"

if [[ ! -r "$PUBLIC_KEY" ]]; then
  /bin/echo "Missing public key: $PUBLIC_KEY" >&2
  exit 1
fi

/bin/cat "$PUBLIC_KEY" | /usr/bin/ssh ulisex@10.42.0.2 \
  'umask 077; mkdir -p ~/.ssh; touch ~/.ssh/authorized_keys; key=$(cat); grep -qxF "$key" ~/.ssh/authorized_keys || printf "%s\n" "$key" >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys'

/bin/echo
/bin/echo "SSH key installed. You may close this Terminal window."
