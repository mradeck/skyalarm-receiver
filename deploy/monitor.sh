#!/bin/sh
set -eu
name=$2
case "$name" in rid24|rid5) ;; *) exit 2 ;; esac
case "$1" in
  start)
    # Never detach a connected interface or alter the default route.
    if ip route show default dev "$name" | grep -q . ||
       ip -6 route show default dev "$name" | grep -q . ||
       ip -o addr show dev "$name" scope global | grep -q .; then
      echo "Interface in use" >&2
      exit 1
    fi
    iw dev "$name" info | grep -Eq 'type (managed|monitor)$'
    ip link set dev "$name" down
    iw dev "$name" set type monitor
    ip link set dev "$name" up
    ;;
  stop)
    if [ -e "/sys/class/net/$name" ]; then
      ip link set dev "$name" down
      iw dev "$name" set type managed
    fi
    ;;
  *) exit 2 ;;
esac
