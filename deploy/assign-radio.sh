#!/bin/sh
# Explicitly reserve one USB Wi-Fi radio by permanent MAC at next boot.
set -eu
name=$1
mac=$2
case "$name" in rid24|rid5) ;; *) exit 2 ;; esac
if [ "${#mac}" -ne 17 ] || ! printf '%s\n' "$mac" | grep -Eq '^([0-9a-f]{2}:){5}[0-9a-f]{2}$'; then exit 2; fi
install -d /etc/systemd/network /etc/NetworkManager/conf.d /etc/udev/rules.d
if grep -Fqs "$mac" /etc/systemd/network/10-skyalarm-*.link; then
  echo "This radio already has a role" >&2
  exit 1
fi
set -C
cat > "/etc/systemd/network/10-skyalarm-$name.link" <<EOF
[Match]
PermanentMACAddress=$mac
Path=*-usb-*
[Link]
Name=$name
EOF
cat > "/etc/NetworkManager/conf.d/90-skyalarm-$name.conf" <<EOF
[device-skyalarm-$name]
match-device=interface-name:$name
managed=0
EOF
cat > "/etc/udev/rules.d/90-skyalarm-$name.rules" <<EOF
ACTION=="add", SUBSYSTEM=="net", KERNEL=="$name", TAG+="systemd", ENV{SYSTEMD_WANTS}+="skyalarm-monitor@$name.service"
EOF
echo "Reserved $name. Reboot after finishing radio assignments."
