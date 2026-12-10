#!/usr/bin/env python3
"""Renders the display on the PC with sample flights, without Home Assistant or AppDaemon.

    pip install Pillow requests
    python3 tools/preview.py            # -> preview/planes.gif, preview/radar.png, preview/detail.png
    python3 tools/preview.py --rain     # with RainViewer rain radar (needs internet)
    python3 tools/preview.py --rain home=53.55,9.99   # somewhere else (where it rains right now)

Airline logos are taken from logos/ (e.g. DLH.png), see README.

Handy to try out options before changing apps.yaml: pass them as key=value, e.g.
    python3 tools/preview.py title="MY RADAR" radius_km=50
"""
import os
import sys
import time
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "preview")

# --- minimal stand-in for appdaemon.plugins.hass.hassapi ---
HOME = {"latitude": 50.05, "longitude": 8.70}
NOW = time.time()
FLIGHTS = [
    dict(callsign="DLH4AB", latitude=50.10, longitude=8.62, altitude=6200, heading=250, ground_speed=280,
         vertical_speed=1800, distance=8.2, airline="Lufthansa", airline_icao="DLH", aircraft_code="A20N",
         aircraft_model="Airbus A320neo", airport_origin_city="Frankfurt", airport_origin_code_iata="FRA",
         airport_destination_city="Lisbon", airport_destination_code_iata="LIS",
         airport_destination_name="Humberto Delgado Airport", time_estimated_arrival=NOW + 2.6 * 3600),
    dict(callsign="EZY6PN", latitude=50.03, longitude=8.86, altitude=3100, heading=70, ground_speed=210,
         vertical_speed=-1100, distance=10.5, airline="easyJet", airline_icao="EZY", aircraft_code="A319",
         aircraft_model="Airbus A319-111", airport_origin_city="London", airport_origin_code_iata="LGW",
         airport_destination_city="Frankfurt", airport_destination_code_iata="FRA",
         airport_destination_name="Frankfurt am Main Airport", time_estimated_arrival=NOW + 11 * 60),
    dict(callsign="AFR2TK", latitude=50.21, longitude=8.71, altitude=36000, heading=180, ground_speed=460,
         vertical_speed=0, distance=17.8, airline="Air France", airline_icao="AFR", aircraft_code="B77W",
         aircraft_model="Boeing 777-328(ER)", airport_origin_city="Paris", airport_origin_code_iata="CDG",
         airport_destination_city="Dubai", airport_destination_code_iata="DXB",
         airport_destination_name="Dubai International Airport", time_estimated_arrival=NOW + 5.8 * 3600),
    dict(callsign="DCHAX", latitude=49.95, longitude=8.62, altitude=1500, heading=320, ground_speed=110,
         vertical_speed=-300, distance=13.1, aircraft_code="EC35", aircraft_model="Airbus Helicopters H135"),
]


class Hass:
    def __init__(self, args):
        self.args = args

    def log(self, msg, level="INFO"):
        print(f"{level}: {msg}")

    def error(self, msg):
        print("ERROR:", msg)

    def run_every(self, *a, **k):
        pass

    def get_state(self, entity_id, attribute=None):
        if entity_id.startswith("zone."):
            return {"attributes": HOME}
        return {"attributes": {"flights": FLIGHTS}}


hassapi = types.ModuleType("hassapi")
hassapi.Hass = Hass
for name in ("appdaemon", "appdaemon.plugins", "appdaemon.plugins.hass"):
    sys.modules[name] = types.ModuleType(name)
sys.modules["appdaemon.plugins.hass.hassapi"] = hassapi
sys.path.insert(0, os.path.join(ROOT, "apps"))

import geekmagic_planes_app as app  # noqa: E402
from PIL import Image  # noqa: E402

args = {
    "geekmagic_ip": [],
    "local_logo_dir": os.path.join(ROOT, "logos"),
    "vehicle_icon_dir": os.path.join(ROOT, "icons"),
    "gif_file": os.path.join(OUT, "planes.gif"),
    "still_file": os.path.join(OUT, "radar.png"),
    "www_gif_file": "",
    "rain_enabled": "--rain" in sys.argv,
    "detail_count": 3,
}
for a in sys.argv[1:]:
    if "=" in a:
        k, v = a.split("=", 1)
        args[k] = int(v) if v.isdigit() else v

# home=LAT,LON moves the home zone and the sample flights to another place (e.g. where it rains)
if "home" in args:
    lat, lon = (float(x) for x in str(args.pop("home")).split(","))
    dlat, dlon = lat - HOME["latitude"], lon - HOME["longitude"]
    HOME.update(latitude=lat, longitude=lon)
    for f in FLIGHTS:
        f["latitude"] += dlat
        f["longitude"] += dlon

os.makedirs(OUT, exist_ok=True)
p = app.GeekmagicPlanes(args)
p.initialize()
p.run({})

gif = Image.open(args["gif_file"])
for i in range(gif.n_frames):  # first detail view = first frame shown for detail_ms
    gif.seek(i)
    if gif.info.get("duration") == p.detail_ms:
        gif.convert("RGB").save(os.path.join(OUT, "detail.png"))
        break
print("written:", ", ".join(sorted(os.listdir(OUT))), "in", OUT)
