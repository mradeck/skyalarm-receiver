# SkyAlarm Receiver

[English](README.md) · [Raspberry Pi einrichten](docs/raspberry-pi.md) · [API und Tests](docs/interface.md)

Der Raspberry Pi empfängt Drohnen über Direct Remote ID und Flugzeuge über ADS-B. Du kannst die Daten im eigenen Dashboard oder in einer lokalen Ausgabe von [SkyAlarm](https://skyalarm.netlify.app/skyalarm.html) anzeigen. Ein Layer400-Konto, eine Cloud-Anbindung oder ein Abo brauchst du dafür nicht.

**Experimentell.** Getestet wurden synthetische Funkmeldungen, ein echter readsb-Prozess und die Anzeige im Browser. Der Praxistest mit Funkadaptern, Bluetooth-Controller und Stromversorgung am Pi steht aus. Fehlende Meldungen sind kein Nachweis für freien Luftraum. Das System ist keine Kollisionswarnanlage.

![Dashboard mit einer simulierten Drohne und einem simulierten Flugzeug](docs/demo.png)

## Ohne Hardware ausprobieren

Im Projektordner mit Python ab Version 3.11 starten. Die Demo benötigt keine zusätzlichen Python-Pakete.

```sh
python3 -m skyreceiver --demo
```

[Dashboard öffnen](http://127.0.0.1:8754/). Die simulierten Flugbewegungen liegen bei München. Die WLAN- und BLE-Beispiele durchlaufen die Decoder direkt im Speicher. Es wird nichts per Funk ausgesendet. Mit Strg+C beenden.

## Was die Station kann

- **WLAN.** Ein eigener Adapter je physischem Funkgerät. Feste Frequenz, Wechselbetrieb oder zwei Sticks parallel. Das Beispiel nutzt 2437 und 5745 MHz. Die tatsächliche Verfügbarkeit hängt von Adapter, Treiber und lokalen Regeln ab.
- **Bluetooth LE.** Passiver Empfang über BlueZ und Bleak. Extended Advertising und Coded PHY benötigen Unterstützung durch die gesamte Empfangskette.
- **Flugzeuge.** Lokale Datei `aircraft.json` aus readsb lesen. Bestehende Installation weiterverwenden oder den optionalen RTL-SDR-Dienst einrichten. Eine Weiterleitung an Tracking-Netze ist nicht konfiguriert.
- **Datenschutz.** Kurzlebige Zufallskennungen für Drohnen. Keine Flugverlaufsdatenbank, Rohpaketprotokolle oder Pilotenpositionen in der API. Flugzeugadressen und Live-Positionen bleiben sensible Daten. HTTP lauscht nur auf dem lokalen Rechner.
- **SkyAlarm.** Lokaler Betrieb, Hybridmodus und Onlinebetrieb. Im lokalen Modus gibt es eine relative Positionsanzeige ohne externe Kartenkacheln, Wetter und Geozonen. Der Drohnenhinweis bezieht sich auf den horizontalen Abstand. Ohne Geländehöhe bleibt im lokalen und hybriden Betrieb der Höhenalarm für Flugzeuge aus.

## Entwicklung

```sh
python3 -m unittest discover -s tests -v
node --test tests/*.test.mjs
```

Die [Testanleitung](docs/interface.md) erklärt die Prüfungen mit readsb, Chrome und im Feld. GitHub Actions baut zudem readsb mit RTL-SDR-Unterstützung und startet die Linux-Dienste mit Testdaten.

## Lizenz und Herkunft

Eigener Code steht unter der [MIT-Lizenz](LICENSE). Der integrierte Parser basiert auf [dump3411](https://github.com/ifnull/dump3411/tree/c558b33de5da4566256b12c57122e2f2fa69d1c5) unter der [MIT-Lizenz von Daniel Smith](skyreceiver/odid/LICENSE). Funksteuerung, Zielverwaltung und Webserver sind eigenständig implementiert. [readsb](https://github.com/wiedehopf/readsb) läuft separat unter GPL-3.0-or-later. SkyAlarm und Leaflet werden für die optionale lokale Ausgabe separat bezogen. Ihre Rechte und Lizenzhinweise bleiben bestehen.
