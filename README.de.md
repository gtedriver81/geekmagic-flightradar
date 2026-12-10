# GeekMagic-Flugradar für Home Assistant

[English version](README.md)

Eine [AppDaemon](https://appdaemon.readthedocs.io)-App, die ein kleines **GeekMagic**-Display
(SmallTV Ultra und ähnliche Modelle mit 240×240 Pixeln) in ein Live-Flugradar verwandelt.
Sie zeigt die Flugzeuge rund um dein Zuhause, darunter den Regenradar, und für die nächsten Flugzeuge je eine Detailansicht.

![Animiertes Display](docs/planes.gif)

| Regenradar | Mit Airline-Logos | Detailansicht mit Logo | Ohne Logos |
|---|---|---|---|
| ![Radar mit Regen](docs/rain.png) | ![Radar mit Airline-Logos](docs/logos_radar.png) | ![Detailansicht mit Airline-Logo](docs/logos_detail.png) | ![Radar mit Fahrzeugsymbolen](docs/radar.png) |

Die Screenshots sind mit `tools/preview.py` und Beispielflügen entstanden. Der Regen sind echte Daten von RainViewer.

**Funktionen**

- **Radaransicht**: Flugzeuge in einem Umkreis um deine Home-Zone. Sie bewegen sich flüssig in Flugrichtung.
  Die Farbe zeigt die Steigrate: grün = steigt, gelb = Reiseflug, rot = sinkt.
  Symbole für Flugzeug, Hubschrauber und Segelflieger drehen sich in Flugrichtung.
- **Detailansicht** für jedes der nächsten Flugzeuge: Rufzeichen, Airline (mit Logo, wenn du eins bereitstellst), Flugzeugtyp,
  Start, Ziel, Restflugzeit, Höhe, Geschwindigkeit, Kurs und Entfernung.
- **Regenradar** von [RainViewer](https://www.rainviewer.com) als Hintergrund des Radarkreises, im selben Maßstab wie die Flugzeuge.
- Hochladen auf **ein oder mehrere Displays**. Zusätzlich landen das GIF und ein Standbild in `/config/www`, für Dashboards oder andere Displays.
- Daten aus der **Flightradar24-Integration** von Home Assistant. Kein API-Schlüssel und kein eigenes Konto nötig.

## So funktioniert es

Alle 60 Sekunden liest die App `sensor.flightradar24_current_in_area` und zeichnet ein animiertes GIF.
Das GIF wechselt zwischen Radar → Details zu Flugzeug 1 → Radar → Details zu Flugzeug 2 → …
Die App lädt das GIF über die Weboberfläche des Displays ins Fotoalbum (`/doUpload`).
Das Display behält seine Original-Firmware und braucht keine Änderungen.

## Voraussetzungen

- Home Assistant OS oder Supervised (für die AppDaemon-App), oder ein separat installiertes AppDaemon
- Ein GeekMagic-Display mit Original-Firmware und Fotoalbum (getestet: SmallTV Ultra, 240×240) im selben Netz
- Internetzugang für Flightradar24 und, optional, RainViewer

## Installation

### 1. Flightradar24-Integration

*Einstellungen → Geräte & Dienste → Integration hinzufügen → Flightradar24*.
In den Optionen der Integration den Radius einstellen. Er sollte mindestens so groß sein wie `radius_km` der App (Standard 30 km).
Danach gibt es `sensor.flightradar24_current_in_area`. Prüf die Entitäts-ID unter *Einstellungen → Entitäten*.
Weicht sie ab, trag sie als `fr24_entity` ein.

### 2. AppDaemon

*Einstellungen → Apps → App-Store → AppDaemon* (Home Assistant Community Apps) installieren.
Im Reiter **Konfiguration** der App die Python-Pakete eintragen und die App starten:

```yaml
python_packages:
  - Pillow
  - requests
```

### 3. Dateien kopieren

Kopier die Dateien in diese Ordner, z. B. mit der App *Samba share* oder *Studio Code Server*:

| Datei aus diesem Repository | Ziel |
|---|---|
| `apps/geekmagic_planes_app.py` | AppDaemon-Apps-Ordner: `addon_configs/a0d7b954_appdaemon/apps/` |
| `apps/geekmagic_planes.yaml` | derselbe Ordner; die IP des Displays als `geekmagic_ip` eintragen |
| `icons/plane.png`, `heli.png`, `glider.png` | `config/vehicle_icons/` |
| optional: eine TrueType-Schrift, z. B. `DejaVuSansMono.ttf` | `config/fonts/` |
| optional: Airline-Logos | `config/airline_logos/`, benannt nach ICAO- oder IATA-Code: `DLH.png`, `BAW.png`, … (siehe unten) |

### Airline-Logos (optional)

Die Logos in den Screenshots stammen aus **[Jxck-S/airline-logos](https://github.com/Jxck-S/airline-logos)**,
Ordner `flightaware_logos` (rund 1.600 PNGs, 90×90, benannt nach ICAO-Code).
Sie sind nicht in diesem Repository enthalten, weil sie Marken der Airlines sind (siehe den Fair-Use-Hinweis dort).
Zum Installieren in der App *Terminal & SSH* ausführen:

```sh
git clone --depth 1 https://github.com/Jxck-S/airline-logos /tmp/airline-logos
mkdir -p /config/airline_logos
cp /tmp/airline-logos/flightaware_logos/*.png /config/airline_logos/
rm -rf /tmp/airline-logos
```

Ohne Logo zeigt die App das Fahrzeugsymbol (Flugzeug, Hubschrauber oder Segelflieger).

AppDaemon lädt die App automatisch. Im AppDaemon-Protokoll sollte jede Minute diese Zeile erscheinen:
`OK: 33 frames (radar anim 10), rain=yes, uploaded to 192.168.1.50`.

### 4. GeekMagic-Display

1. Die Weboberfläche des Displays öffnen (`http://<IP des Displays>`).
2. Das Display auf das Theme **Fotoalbum** stellen, damit es hochgeladene Bilder zeigt.
3. Nach dem ersten Durchlauf erscheint `planes.gif` im Album. Lösch andere Bilder, wenn das Display nur das Radar zeigen soll.

Gib dem Display im Router eine feste IP-Adresse, damit der Upload es immer findet.

## Optionen

Die Optionen stehen in `geekmagic_planes.yaml`. Pflicht ist nur `geekmagic_ip`.

| Option | Standard | Bedeutung |
|---|---|---|
| `geekmagic_ip` | – | IP des Displays oder eine Liste von IPs |
| `fr24_entity` | `sensor.flightradar24_current_in_area` | Flightradar24-Sensor |
| `home_zone` | `zone.home` | Mittelpunkt des Radars |
| `radius_km` | `30` | Radius des Radars in km |
| `detail_count` | `5` | Detailansichten für die nächsten N Flugzeuge (max. 5) |
| `update_interval_seconds` | `60` | Wie oft ein neues GIF entsteht |
| `title` | `FLIGHT RADAR` | Kopfzeile der Radaransicht, z. B. der Name deines Ortes |
| `radar_ms` / `detail_ms` | `6000` / `9000` | Wie lange Radar / eine Detailansicht zu sehen ist (ms) |
| `radar_anim_frames` | `10` | Animationsbilder des Radars (mehr = flüssiger, größeres GIF) |
| `rotate_icons` | `true` | Fahrzeugsymbole in Flugrichtung drehen |
| `vs_climb_fpm` / `vs_desc_fpm` | `200` / `-200` | Steig-/Sinkrate (ft/min), ab der ein Flugzeug grün / rot ist |
| `vehicle_icon_dir` | `/homeassistant/vehicle_icons` | Ordner mit `plane.png`, `heli.png`, `glider.png` |
| `local_logo_dir` | `/homeassistant/airline_logos` | Ordner mit Airline-Logos |
| `font_file` | – | TrueType-Schrift; sonst `/homeassistant/fonts/DejaVuSansMono.ttf` usw., sonst die Schrift von Pillow |
| `logo_size_radar` / `logo_size_detail` | `22` / `64` | Logogröße in px |
| `gif_file` | `/homeassistant/tmp/planes.gif` | Arbeitsdatei |
| `still_file` | `/homeassistant/www/geekmagic/planes_radar.png` | Standbild des Radars, erreichbar unter `/local/geekmagic/planes_radar.png`. `""` = aus |
| `www_gif_file` | `/homeassistant/www/geekmagic/planes.gif` | Kopie des GIFs, erreichbar unter `/local/geekmagic/planes.gif`. `""` = aus |
| `rain_enabled` | `true` | Regenradar an/aus |
| `rain_opacity` / `rain_brightness` | `0.7` / `0.55` | Deckkraft und Helligkeit des Regens |
| `rain_color` | `2` | Farbschema von RainViewer |
| `rain_max_age_seconds` | `1800` | Ältere Regendaten ausblenden |

## Vorschau am PC

`tools/preview.py` zeichnet das Display mit Beispielflügen, ganz ohne Home Assistant:

```sh
pip install Pillow requests
python3 tools/preview.py                     # -> preview/planes.gif, radar.png, detail.png
python3 tools/preview.py --rain title="MEIN RADAR" radius_km=50
python3 tools/preview.py --rain home=50.90,4.48   # Zuhause + Beispielflüge verschieben, z. B. dorthin, wo es regnet
```

Für Logos in der Vorschau ein paar PNGs (z. B. `DLH.png`, `EZY.png`, `AFR.png`) nach `logos/` kopieren.
`tools/make_icons.py` zeichnet die Fahrzeugsymbole in `icons/`.

## Fehlersuche

| Meldung im Protokoll | Lösung |
|---|---|
| `Entity sensor.flightradar24_current_in_area not found` | Flightradar24-Integration installieren oder `fr24_entity` setzen |
| `Upload to … failed` | Display aus oder IP geändert. IP im Router prüfen und dem Display eine feste Adresse geben |
| `Rain radar not available` | RainViewer nicht erreichbar. Das Radar läuft ohne Regen weiter |
| `Excessive time spent in callback` | Nur eine Warnung, wenn ein Durchlauf länger als 10 s dauert. Kommt sie oft, `radar_anim_frames` oder `detail_count` senken |
| `ModuleNotFoundError: PIL` | `Pillow` und `requests` in die `python_packages` der AppDaemon-App eintragen |

## Lizenz

[MIT](LICENSE). Kein offizielles Projekt von GeekMagic, Flightradar24 oder RainViewer.
Die Flugdaten kommen über die Home-Assistant-Integration von Flightradar24, die Regendaten von RainViewer,
die Airline-Logos (optional, nicht enthalten) von [Jxck-S/airline-logos](https://github.com/Jxck-S/airline-logos).
Es gelten deren Nutzungsbedingungen.
