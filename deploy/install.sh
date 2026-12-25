#!/bin/sh
# Run as root on Raspberry Pi OS (Bookworm or later).
set -eu
cd "$(dirname "$0")/.."
dest=/opt/skyalarm-receiver
conf=/etc/skyalarm-receiver
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo" >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,11)'
getent group skytraffic >/dev/null || groupadd --system skytraffic
for account in skyweb skycollector skyadsb; do
  id "$account" >/dev/null 2>&1 || useradd --system --no-create-home --gid skytraffic --shell /usr/sbin/nologin "$account"
done
if getent group bluetooth >/dev/null; then usermod -aG bluetooth skycollector; fi
install -d "$dest" "$dest/skyreceiver/odid" "$dest/web" "$conf"
install -m 644 skyreceiver/*.py "$dest/skyreceiver/"
install -m 644 skyreceiver/odid/*.py skyreceiver/odid/LICENSE "$dest/skyreceiver/odid/"
install -m 644 web/* "$dest/web/"
install -m 644 LICENSE "$dest/"
install -m 755 deploy/monitor.sh "$dest/"
python3 -m venv "$dest/venv"
"$dest/venv/bin/python" -m pip install --only-binary=:all: 'bleak==3.1.0'
if [ ! -e "$conf/receiver.json" ]; then
  install -m 640 -g skytraffic receiver.example.json "$conf/receiver.json"
fi
install -m 644 deploy/*.service /etc/systemd/system/
if [ -f dist/skyalarm.html ]; then
  install -d "$dest/dist" /etc/systemd/system/skyalarm-web.service.d
  cp -R dist/. "$dest/dist/"
  cat >/etc/systemd/system/skyalarm-web.service.d/app.conf <<EOF
[Service]
ExecStart=
ExecStart=/usr/bin/python3 -B -m skyreceiver --snapshot /run/skyalarm-receiver/traffic.json --app $dest/dist
EOF
fi
systemctl daemon-reload
echo "Review $conf/receiver.json, assign radios, then enable skyalarm-web.service."
