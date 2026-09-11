#!/bin/zsh
set -euo pipefail

ORIGINAL_BACKUP="/etc/pf.conf.pap-original"
PF_TOKEN_OUTPUT="/var/run/com.pap.jetson-pf-enable"

if [[ "$(/usr/bin/id -u)" -ne 0 ]]; then
  /bin/echo "Run with sudo: sudo $0" >&2
  exit 1
fi

if /bin/launchctl print system/com.pap.jetson-nat >/dev/null 2>&1; then
  /bin/launchctl bootout system /Library/LaunchDaemons/com.pap.jetson-nat.plist
fi

if [[ -s "$PF_TOKEN_OUTPUT" ]]; then
  PF_TOKEN="$(/usr/bin/awk '/Token/{print $3}' "$PF_TOKEN_OUTPUT" | /usr/bin/tail -n 1)"
  if [[ -n "$PF_TOKEN" ]]; then
    /sbin/pfctl -X "$PF_TOKEN" || true
  fi
fi

if [[ -e "$ORIGINAL_BACKUP" ]]; then
  /bin/cp -p "$ORIGINAL_BACKUP" /etc/pf.conf
  /sbin/pfctl -nf /etc/pf.conf
  /sbin/pfctl -f /etc/pf.conf
else
  /bin/echo "Warning: $ORIGINAL_BACKUP is missing; /etc/pf.conf was not replaced." >&2
fi

/usr/sbin/sysctl net.inet.ip.forwarding=0
/usr/sbin/networksetup -setdhcp "USB 10/100 LAN"

/bin/rm -f /etc/pf.anchors/com.pap.jetson
/bin/rm -f /usr/local/sbin/pap-jetson-nat-start
/bin/rm -f /Library/LaunchDaemons/com.pap.jetson-nat.plist
/bin/rm -f "$PF_TOKEN_OUTPUT"

/bin/echo "PAP Jetson NAT removed. The USB Ethernet service is back on DHCP."
