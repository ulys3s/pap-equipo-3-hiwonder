#!/bin/zsh
set -euo pipefail

SCRIPT_DIR="${0:A:h}"
EXPECTED_WAN="en0"
EXPECTED_LAN="en17"
EXPECTED_SERVICE="USB 10/100 LAN"
ORIGINAL_BACKUP="/etc/pf.conf.pap-original"

if [[ "$(/usr/bin/id -u)" -ne 0 ]]; then
  /bin/echo "Run with sudo: sudo $0" >&2
  exit 1
fi

if [[ "$(/usr/bin/uname -s)" != "Darwin" ]]; then
  /bin/echo "This installer is only for macOS." >&2
  exit 1
fi

for iface in "$EXPECTED_WAN" "$EXPECTED_LAN"; do
  if ! /sbin/ifconfig "$iface" >/dev/null 2>&1; then
    /bin/echo "Required interface $iface is not present." >&2
    exit 1
  fi
done

DEFAULT_IF="$(/sbin/route -n get default 2>/dev/null | /usr/bin/awk '/interface:/{print $2; exit}')"
if [[ "$DEFAULT_IF" != "$EXPECTED_WAN" ]]; then
  /bin/echo "Default route is $DEFAULT_IF, expected Wi-Fi $EXPECTED_WAN. No changes made." >&2
  exit 1
fi

if ! /usr/bin/grep -q 'load anchor "com.apple" from "/etc/pf.anchors/com.apple"' /etc/pf.conf; then
  /bin/echo "Current /etc/pf.conf is not the expected Apple layout. No changes made." >&2
  exit 1
fi

if [[ ! -e "$ORIGINAL_BACKUP" ]]; then
  /bin/cp -p /etc/pf.conf "$ORIGINAL_BACKUP"
fi

TIMESTAMP="$(/bin/date +%Y%m%d-%H%M%S)"
/bin/cp -p /etc/pf.conf "/etc/pf.conf.pap-before-$TIMESTAMP"

/usr/bin/install -o root -g wheel -m 0644 \
  "$SCRIPT_DIR/pf-anchor-com.pap.jetson" \
  /etc/pf.anchors/com.pap.jetson

/usr/bin/install -o root -g wheel -m 0644 \
  "$SCRIPT_DIR/pf.conf.pap" \
  /etc/pf.conf

/bin/mkdir -p /usr/local/sbin
/usr/sbin/chown root:wheel /usr/local/sbin

/usr/bin/install -o root -g wheel -m 0755 \
  "$SCRIPT_DIR/pap-jetson-nat-start" \
  /usr/local/sbin/pap-jetson-nat-start

/usr/bin/install -o root -g wheel -m 0644 \
  "$SCRIPT_DIR/com.pap.jetson-nat.plist" \
  /Library/LaunchDaemons/com.pap.jetson-nat.plist

/usr/bin/plutil -lint /Library/LaunchDaemons/com.pap.jetson-nat.plist
/sbin/pfctl -nf /etc/pf.conf

if /bin/launchctl print system/com.pap.jetson-nat >/dev/null 2>&1; then
  /bin/echo "com.pap.jetson-nat is already loaded. Use the uninstall script first." >&2
  exit 1
fi

/bin/launchctl bootstrap system /Library/LaunchDaemons/com.pap.jetson-nat.plist
/bin/sleep 2

/bin/echo
/bin/echo "Installed PAP Jetson NAT. Current state:"
/usr/sbin/sysctl net.inet.ip.forwarding
/sbin/ifconfig "$EXPECTED_LAN" | /usr/bin/grep -E 'inet |status:'
/sbin/pfctl -s info | /usr/bin/sed -n '1,8p'
/sbin/pfctl -a com.pap.jetson -s nat
/sbin/pfctl -a com.pap.jetson -s rules
/bin/echo
/bin/echo "Mac gateway ready at 10.42.0.1. Configure the Jetson as 10.42.0.2/24."
/bin/echo "If en17 is reconnected later, run: sudo /usr/local/sbin/pap-jetson-nat-start"
