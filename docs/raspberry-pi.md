# Raspberry Pi installation / Einrichtung

[English overview](../README.md) · [Deutsche Übersicht](../README.de.md) · [Tests](interface.md)

Für Raspberry Pi OS Lite 64 Bit ab Bookworm mit systemd, NetworkManager und Python ab 3.11. Die Installation wurde auf einem Ubuntu-Runner mit Testdaten geprüft. Die USB-Zuordnung auf einem physischen Pi ist noch offen.

## 1. Rechner vorbereiten

Den Pi möglichst über Ethernet verbinden. WLAN für den Internetzugang und dedizierte Monitor-Adapter getrennt halten. Für einen Pi 5 mit mehreren USB-Geräten ein passendes 5-A-Netzteil verwenden, Stromversorgung unter Last prüfen und bei Bedarf einen separat versorgten Hub einsetzen. Die [Pi-Dokumentation](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html) erläutert die USB-Grenzen.

```sh
sudo apt update
sudo apt install git python3-venv iw ethtool bluez
git clone https://github.com/mradeck/skyalarm-receiver.git
cd skyalarm-receiver
python3 -m skyreceiver --demo
```

Der Dienst ist nur auf dem Rechner selbst erreichbar. Zum Test vom Laptop per SSH den lokalen Port weiterleiten. Den Hostnamen anpassen.

```sh
ssh -N -L 8754:127.0.0.1:8754 pi@raspberrypi.local
```

[Dashboard auf dem Laptop](http://127.0.0.1:8754/) öffnen. Vor dem Dienststart die Demo stoppen.

## 2. Optionale SkyAlarm-Ausgabe erzeugen

Aus einem berechtigten SkyAlarm-Checkout und Leaflet entsteht unter `dist/` eine lokale Kopie. Die Quelldateien bleiben unverändert. Geprüfte SkyAlarm-Version ist [926e72f](https://github.com/mradeck/skyalarm/commit/926e72fd0faba71dadf6c65657e7cbaa5ae199cc). Das Skript bricht bei unerwarteten Änderungen an den Einfügestellen ab. Verwende nur vertrauenswürdige Quellverzeichnisse. Die enthaltenen Serverfunktionen werden in den Online-Modi lokal ausgeführt.

Mit Node.js ab 18 und npm im Receiver-Ordner ausführen. Für die Entwicklung wird Node.js 22 verwendet.

```sh
npm ci --ignore-scripts
python3 deploy/build_app.py ../skyalarm-project
python3 -m skyreceiver --demo --app dist
```

[SkyAlarm lokal](http://127.0.0.1:8754/skyalarm.html) öffnen und für die Demo München wählen. Das Menü oben schaltet den Modus um und lädt die Seite neu.

- **Lokal** fragt nur den Pi ab. Die Positionsansicht funktioniert im lokalen Netz ohne Internet. Bei fehlender Geländehöhe bleibt der Höhenalarm aus.
- **Hybrid** verbindet lokale Daten mit den externen Quellen von SkyAlarm. Abfragen für die gewählte Position gehen an deren Anbieter. Externe Dienste können ausfallen. Die lokalen Ziele bleiben verfügbar.
- **Online** verwendet die bisherigen SkyAlarm-Quellen ohne lokalen Empfänger.

Die öffentliche Website greift nicht automatisch auf den Pi zu. Das erzeugte Verzeichnis nicht öffentlich weiterverteilen. Die lokale Ausgabe verwendet einen eigenen Ursprung, damit öffentliche und lokale Service Worker getrennt bleiben.

## 3. Dienste installieren

Die Installation kopiert die Python-Anwendung, Webdateien und gegebenenfalls die lokale SkyAlarm-Ausgabe nach `/opt/skyalarm-receiver`. Sie legt Systemkonten, eine virtuelle Python-Umgebung mit Bleak, vier systemd-Units und eine initiale Konfiguration an. Sie aktiviert keine Funkgeräte. Vorhandene Empfängerkonfigurationen bleiben erhalten.

```sh
sudo deploy/install.sh
sudoedit /etc/skyalarm-receiver/receiver.json
```

Nur vorhandene Eingänge eintragen. [Beispiel mit zwei WLAN-Adaptern](../receiver.example.json). Mit einem Adapter kann man so wechseln.

```json
{
  "wifi": [
    {"interface":"rid24","frequencies_mhz":[2437,5745],"dwell_ms":250}
  ],
  "ble_adapter":"hci0",
  "readsb":"/run/readsb/aircraft.json"
}
```

Für den ersten Test pro Band eine einzelne Frequenz eintragen. Die Bezeichnung `rid24` ist eine Geräterolle. Maßgeblich für die Frequenz ist die Liste. Feste Kanäle 6 und 149 sind Ausgangspunkte. Die [OpenDroneID-Übersicht](https://github.com/opendroneid/opendroneid-core-c) nennt weitere Möglichkeiten. Ein 5-GHz-Videolink beweist keine Remote-ID-Übertragung auf diesem Band.

## 4. Dedizierte WLAN-Adapter

Der [ALFA AWUS036ACM](https://www.alfa.com.tw/products/awus036acm) ist ein Kandidat für beide Bänder. Die reale Verfügbarkeit von 5745 MHz vor Ort prüfen. Tatsächliches Land konfigurieren, keine Sperren umgehen. Der Empfänger verwendet passive Monitor-Schnittstellen und überspringt deaktivierte sowie als Radar/DFS markierte Kanäle.

```sh
iw dev
iw list
iw reg get
ip route show default
sudo ethtool -P wlan1
sudo ethtool -P wlan2
```

**Nur ungenutzte USB-Adapter zuweisen.** Den Anschluss für SSH oder die normale Netzwerkverbindung freilassen. Im folgenden Beispiel die beiden Platzhalter durch die jeweiligen permanenten MAC-Adressen in Kleinbuchstaben ersetzen. Bei nur einem Gerät die zweite Zeile weglassen.

```sh
sudo deploy/assign-radio.sh rid24 02:00:00:00:00:01
sudo deploy/assign-radio.sh rid5 02:00:00:00:00:02
```

Das Skript schreibt je Rolle eine systemd-Linkdatei, eine NetworkManager-Ausnahme und eine udev-Regel. Nach dem nächsten Neustart prüfen, ob `iw dev` für jede Rolle einen eigenen PHY und `type monitor` zeigt. Bei fehlender Zuordnung die permanente Adresse, den USB-Pfad und `systemctl status skyalarm-monitor@rid5` prüfen. Alternativ vorhandene dedizierte Monitor-Interfaces mit ihrem tatsächlichen Namen direkt in der JSON-Datei verwenden.

Zum Zurücknehmen einer Rolle den Kollektor und die zugehörige Monitor-Unit stoppen. Nur die von `assign-radio.sh` für diese Rolle erstellten Dateien in `/etc/systemd/network/`, `/etc/NetworkManager/conf.d/` und `/etc/udev/rules.d/` entfernen und neu starten.

Bluetooth nutzt den [passiven BlueZ-Modus](https://bleak.readthedocs.io/en/latest/backends/linux.html) mit Service-Data-Filter. Bei fehlender Unterstützung wird der Eingang als gestört gemeldet. Die anderen Eingänge laufen weiter. Kein automatischer Wechsel auf aktives Scannen.

## 5. ADS-B einrichten

Bei vorhandenem readsb die Datei in der Konfiguration angeben und die Lesbarkeit für `skycollector` prüfen. Keinen weiteren Decoder auf demselben SDR starten. Für eine Station mit eigenem RTL-SDR kann man [readsb](https://github.com/wiedehopf/readsb) aus dem geprüften Quellstand bauen. Der folgende Ablauf setzt voraus, dass noch keine eigene Installation unter `/usr/local/bin/readsb` existiert.

```sh
sudo apt install build-essential pkg-config libncurses-dev libzstd-dev zlib1g-dev libusb-1.0-0-dev librtlsdr-dev rtl-sdr
git clone https://github.com/wiedehopf/readsb.git ../readsb
git -C ../readsb checkout e970d08b560a0d87dd515571865d07a401907f86
make -C ../readsb -j2 RTLSDR=yes readsb
sudo install -m755 ../readsb/readsb /usr/local/bin/readsb
sudo systemctl enable --now skyalarm-readsb.service
```

Bei diesem Dienst **`/run/skyalarm-readsb/aircraft.json`** als `readsb`-Pfad eintragen. USB-Berechtigungen für die Gruppe `plugdev` und mögliche Belegung durch einen DVB-T-Treiber prüfen. Das Repository enthält weder readsb-Binärdateien noch einen externen Feeder.

## 6. Start und Diagnose

```sh
sudo systemctl enable --now skyalarm-web.service
systemctl status skyalarm-collector skyalarm-web
curl --fail http://127.0.0.1:8754/api/v1/health
journalctl -u skyalarm-collector -n 40
```

Der Webdienst startet den Kollektor mit. Nach Konfigurationsänderungen `sudo systemctl restart skyalarm-collector` ausführen. Der Webdienst läuft ohne Funkberechtigungen und liest ausschließlich den bereinigten Snapshot unter `/run/skyalarm-receiver/`. Für die Funkdienste gelten die lokalen Empfangs- und Datenschutzregeln. Vor einem öffentlichen oder gewerblichen Einsatz die Zulässigkeit separat prüfen.

## 7. Smartphone über HTTPS

Für ein privates Netz liegt eine [Caddy-Vorlage](../deploy/Caddyfile) für Caddy ab 2.8 bei. Den Namen `skyalarm.home.arpa` im lokalen DNS auf den Pi auflösen. Das Passwort mit `caddy hash-password` interaktiv setzen und den erzeugten Hash über die Dienstumgebung als `SKYALARM_HASH` bereitstellen. Die Vorlage in die eigene Caddy-Konfiguration einbinden, validieren und neu laden. Den lokalen CA-Vertrauensanker nur auf eigenen Geräten und erst nach Prüfung installieren. [Caddy erklärt lokale Zertifikate](https://caddyserver.com/docs/automatic-https).

Die Vorlage beschränkt den Zugriff auf private Netze und verlangt die Anmeldung als `pilot`. Keine Portfreigabe am Internetrouter einrichten. Für den ersten Test reicht der SSH-Tunnel aus Schritt 1.
