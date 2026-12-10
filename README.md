# GeekMagic flight radar for Home Assistant

[Deutsche Version](README.de.md)

An [AppDaemon](https://appdaemon.readthedocs.io) app that turns a small **GeekMagic** display
(SmallTV Ultra and similar 240×240 models) into a live flight radar.
It shows the aircraft around your home, with the rain radar underneath, plus a detail view for each of the nearest aircraft.

![Animated display](docs/planes.gif)

| Rain radar | With airline logos | Detail view with logo | Without logos |
|---|---|---|---|
| ![Radar with rain](docs/rain.png) | ![Radar with airline logos](docs/logos_radar.png) | ![Detail view with airline logo](docs/logos_detail.png) | ![Radar with vehicle icons](docs/radar.png) |

The screenshots were made with `tools/preview.py` and sample flights. The rain is real RainViewer data.

**Features**

- **Radar view**: aircraft within a radius around your home zone. They move smoothly along their heading.
  Colors show the vertical speed: green = climbing, yellow = level, red = descending.
  Plane, helicopter and glider icons turn to the heading.
- **Detail view** for each of the nearest aircraft: callsign, airline (with logo, if you provide one), aircraft type,
  origin, destination, time to arrival, altitude, speed, heading and distance.
- **Rain radar** from [RainViewer](https://www.rainviewer.com) as background of the radar circle, on the same scale as the aircraft.
- Uploads to **one or more displays**. Also writes the GIF and a still image to `/config/www`, for dashboards or other displays.
- Data from the **Flightradar24 integration** of Home Assistant. No API key and no extra account needed.

## How it works

Every 60 seconds the app reads `sensor.flightradar24_current_in_area` and renders an animated GIF.
The GIF alternates radar → detail of aircraft 1 → radar → detail of aircraft 2 → …
The app uploads the GIF to the display's photo album over its web interface (`/doUpload`).
The display needs its stock firmware and no changes.

## Requirements

- Home Assistant OS or Supervised (for the AppDaemon app), or AppDaemon installed separately
- A GeekMagic display with stock firmware and a photo album (tested: SmallTV Ultra, 240×240) in the same network
- Internet access for Flightradar24 and, optionally, RainViewer

## Installation

### 1. Flightradar24 integration

*Settings → Devices & services → Add integration → Flightradar24*.
Set the radius in the integration's options. It should be at least as large as `radius_km` of the app (default 30 km).
Afterwards you have `sensor.flightradar24_current_in_area`. Check the entity ID under *Settings → Entities*.
If it is different, set it as `fr24_entity`.

### 2. AppDaemon

*Settings → Apps → App store → AppDaemon* (Home Assistant Community Apps), install it.
In the app's **Configuration** tab add the Python packages and start it:

```yaml
python_packages:
  - Pillow
  - requests
```

### 3. Copy the files

Copy the files into these folders, e.g. with the *Samba share* or *Studio Code Server* app:

| File from this repository | Destination |
|---|---|
| `apps/geekmagic_planes_app.py` | AppDaemon apps folder: `addon_configs/a0d7b954_appdaemon/apps/` |
| `apps/geekmagic_planes.yaml` | same folder; enter the display's IP as `geekmagic_ip` |
| `icons/plane.png`, `heli.png`, `glider.png` | `config/vehicle_icons/` |
| optional: a TrueType font, e.g. `DejaVuSansMono.ttf` | `config/fonts/` |
| optional: airline logos | `config/airline_logos/`, named by ICAO or IATA code: `DLH.png`, `BAW.png`, … (see below) |

### Airline logos (optional)

The logos in the screenshots come from **[Jxck-S/airline-logos](https://github.com/Jxck-S/airline-logos)**,
folder `flightaware_logos` (about 1,600 PNGs, 90×90, named by ICAO code).
They are not included in this repository, because they are the airlines' trademarks (see the fair-use notice there).
To install them, run this in the *Terminal & SSH* app:

```sh
git clone --depth 1 https://github.com/Jxck-S/airline-logos /tmp/airline-logos
mkdir -p /config/airline_logos
cp /tmp/airline-logos/flightaware_logos/*.png /config/airline_logos/
rm -rf /tmp/airline-logos
```

Without a logo, the app shows the vehicle icon (plane, helicopter or glider).

AppDaemon loads the app automatically. In the AppDaemon log you should see this line every minute:
`OK: 33 frames (radar anim 10), rain=yes, uploaded to 192.168.1.50`.

### 4. GeekMagic display

1. Open the display's web interface (`http://<IP of the display>`).
2. Switch the display to the **photo album** theme, so it shows the uploaded images.
3. After the first run, `planes.gif` appears in the album. Delete other images if the display should show only the radar.

Give the display a fixed IP address in your router, so the upload always finds it.

## Options

Set the options in `geekmagic_planes.yaml`. Only `geekmagic_ip` is required.

| Option | Default | Meaning |
|---|---|---|
| `geekmagic_ip` | – | IP of the display, or a list of IPs |
| `fr24_entity` | `sensor.flightradar24_current_in_area` | Flightradar24 sensor |
| `home_zone` | `zone.home` | Center of the radar |
| `radius_km` | `30` | Radar radius in km |
| `detail_count` | `5` | Detail views for the nearest N aircraft (max. 5) |
| `update_interval_seconds` | `60` | How often a new GIF is made |
| `title` | `FLIGHT RADAR` | Top line of the radar view, e.g. the name of your town |
| `radar_ms` / `detail_ms` | `6000` / `9000` | How long the radar / a detail view is shown (ms) |
| `radar_anim_frames` | `10` | Animation frames of the radar (more = smoother, bigger GIF) |
| `rotate_icons` | `true` | Turn vehicle icons to the heading |
| `vs_climb_fpm` / `vs_desc_fpm` | `200` / `-200` | Vertical speed (ft/min) from which an aircraft is green / red |
| `vehicle_icon_dir` | `/homeassistant/vehicle_icons` | Folder with `plane.png`, `heli.png`, `glider.png` |
| `local_logo_dir` | `/homeassistant/airline_logos` | Folder with airline logos |
| `font_file` | – | TrueType font; otherwise `/homeassistant/fonts/DejaVuSansMono.ttf` etc., otherwise Pillow's font |
| `logo_size_radar` / `logo_size_detail` | `22` / `64` | Logo size in px |
| `gif_file` | `/homeassistant/tmp/planes.gif` | Working file |
| `still_file` | `/homeassistant/www/geekmagic/planes_radar.png` | Still image of the radar, at `/local/geekmagic/planes_radar.png`. `""` = off |
| `www_gif_file` | `/homeassistant/www/geekmagic/planes.gif` | Copy of the GIF, at `/local/geekmagic/planes.gif`. `""` = off |
| `rain_enabled` | `true` | Rain radar on/off |
| `rain_opacity` / `rain_brightness` | `0.7` / `0.55` | Opacity and brightness of the rain |
| `rain_color` | `2` | RainViewer color scheme |
| `rain_max_age_seconds` | `1800` | Hide rain data older than this |

## Preview on the PC

`tools/preview.py` renders the display with sample flights, without Home Assistant:

```sh
pip install Pillow requests
python3 tools/preview.py                     # -> preview/planes.gif, radar.png, detail.png
python3 tools/preview.py --rain title="MY RADAR" radius_km=50
python3 tools/preview.py --rain home=50.90,4.48   # move home + sample flights, e.g. to where it rains
```

For logos in the preview, copy a few PNGs (e.g. `DLH.png`, `EZY.png`, `AFR.png`) to `logos/`.
`tools/make_icons.py` draws the vehicle icons in `icons/`.

## Troubleshooting

| Log message | Fix |
|---|---|
| `Entity sensor.flightradar24_current_in_area not found` | Install the Flightradar24 integration, or set `fr24_entity` |
| `Upload to … failed` | Display off or IP changed. Check the IP in the router and give the display a fixed address |
| `Rain radar not available` | RainViewer unreachable. The radar keeps running without rain |
| `Excessive time spent in callback` | Just a warning when a run takes over 10 s. Lower `radar_anim_frames` or `detail_count` if it happens often |
| `ModuleNotFoundError: PIL` | Add `Pillow` and `requests` to the AppDaemon app's `python_packages` |

## License

[MIT](LICENSE). Not affiliated with GeekMagic, Flightradar24 or RainViewer.
Flight data comes from Flightradar24 through the Home Assistant integration, rain data from RainViewer,
airline logos (optional, not included) from [Jxck-S/airline-logos](https://github.com/Jxck-S/airline-logos).
Their terms of use apply.
