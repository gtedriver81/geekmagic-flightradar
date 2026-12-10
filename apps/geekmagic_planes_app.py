"""
GeekMagic flight radar - AppDaemon app for Home Assistant.

Renders an animated GIF (240x240) of the aircraft around your home and uploads it to one or
more GeekMagic displays (SmallTV Ultra and similar, stock firmware with photo album):

  - radar view: aircraft within radius_km around the home zone, animated along their heading,
    colored by vertical speed (green = climbing, yellow = level, red = descending)
  - detail view for each of the nearest aircraft: callsign, airline, type, origin, destination,
    time to arrival, altitude, speed, heading and distance
  - optional rain radar from RainViewer as background of the radar circle

Data source: the Flightradar24 integration of Home Assistant (sensor.flightradar24_current_in_area).
All options are set in apps.yaml, see apps/geekmagic_planes.yaml.
Paths "/homeassistant/..." point to the Home Assistant config folder inside the AppDaemon app.

https://github.com/gtedriver81/geekmagic-flightradar  (MIT license)
"""

import io
import os
import math
import re
import shutil
import time
import traceback
from datetime import datetime, timezone

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageEnhance, ImageFilter, ImageChops
import appdaemon.plugins.hass.hassapi as hass

W = H = 240

# Radar circle geometry (shared by background, rain and aircraft)
CX, CY = 120, 132
RMAX = 92

RAINVIEWER_API = "https://api.rainviewer.com/public/weather-maps.json"
EARTH_CIRC_KM = 40075.016686


class GeekmagicPlanes(hass.Hass):

    def initialize(self):
        # --- Options from apps.yaml ---
        self.fr24_entity = self.args.get("fr24_entity", "sensor.flightradar24_current_in_area")
        self.home_zone = self.args.get("home_zone", "zone.home")
        # Required: one IP or a list of IPs - the same GIF is uploaded to every display
        ips = self.args["geekmagic_ip"]
        self.geekmagic_ips = [ips] if isinstance(ips, str) else list(ips)

        self.radius_km = float(self.args.get("radius_km", 30))
        self.detail_count = min(int(self.args.get("detail_count", 5)), 5)

        self.radar_ms = int(self.args.get("radar_ms", 6000))
        self.detail_ms = int(self.args.get("detail_ms", 9000))

        self.radar_anim_frames = int(self.args.get("radar_anim_frames", 10))
        self.radar_anim_max_dt = float(self.args.get("radar_anim_max_dt", 1.0))

        self.local_logo_dir = self.args.get("local_logo_dir", "/homeassistant/airline_logos")
        self.vehicle_icon_dir = self.args.get("vehicle_icon_dir", "/homeassistant/vehicle_icons")

        self.logo_size_detail = int(self.args.get("logo_size_detail", 64))
        self.logo_size_radar = int(self.args.get("logo_size_radar", 22))
        self.icon_size_radar = int(self.args.get("icon_size_radar", self.logo_size_radar))
        self.icon_size_detail = int(self.args.get("icon_size_detail", self.logo_size_detail - 12))
        # Rotate the generic vehicle icons on the radar to the aircraft's heading
        self.rotate_icons = bool(self.args.get("rotate_icons", True))

        self.vs_climb_fpm = int(self.args.get("vs_climb_fpm", 200))
        self.vs_desc_fpm = int(self.args.get("vs_desc_fpm", -200))

        self.gif_file = self.args.get("gif_file", "/homeassistant/tmp/planes.gif")

        # Title in the top line of the radar view
        self.title = str(self.args.get("title", "FLIGHT RADAR"))
        # Optional TrueType font (e.g. /homeassistant/fonts/DejaVuSansMono.ttf)
        self.font_file = self.args.get("font_file")
        interval = int(self.args.get("update_interval_seconds", 60))

        # Still image of the radar (incl. rain) for other displays or a camera entity.
        # In /config/www it is served at http://<HA>:8123/local/geekmagic/planes_radar.png. Empty = off.
        self.still_file = self.args.get("still_file", "/homeassistant/www/geekmagic/planes_radar.png")
        # Copy of the animated GIF in www -> http://<HA>:8123/local/geekmagic/planes.gif. Empty = off.
        self.www_gif_file = self.args.get("www_gif_file", "/homeassistant/www/geekmagic/planes.gif")

        # --- Rain radar (RainViewer) ---
        self.rain_enabled = bool(self.args.get("rain_enabled", True))
        self.rain_zoom = min(int(self.args.get("rain_zoom", 7)), 7)        # RainViewer: max. zoom 7
        self.rain_tile_size = int(self.args.get("rain_tile_size", 512))     # 256 or 512
        self.rain_color = int(self.args.get("rain_color", 2))               # 2 = Universal Blue
        self.rain_smooth = int(self.args.get("rain_smooth", 1))             # 1 = smoothed
        self.rain_snow = int(self.args.get("rain_snow", 1))                 # 1 = show snow in its own colors
        self.rain_opacity = float(self.args.get("rain_opacity", 0.7))       # 0..1 opacity
        self.rain_brightness = float(self.args.get("rain_brightness", 0.55))  # <1 = darker
        self.rain_meta_refresh = int(self.args.get("rain_meta_refresh_seconds", 300))
        self.rain_max_age = int(self.args.get("rain_max_age_seconds", 1800))  # older -> hide

        self._rain_meta_cache = None
        self._rain_meta_ts = 0.0
        self._rain_key = None
        self._rain_layer = None
        self._rain_ts = None

        self._http = requests.Session()
        self._http.headers["User-Agent"] = "geekmagic-flightradar/1.0 (AppDaemon)"

        self._icon_cache = {}
        self.fonts = self.get_fonts()

        self.run_every(self.run, "now", interval)

    # -------------------------
    # HA helpers
    # -------------------------
    def ha_state_attrs(self, entity_id):
        attrs = self.get_state(entity_id, attribute="all")
        if attrs is None:
            raise RuntimeError(f"Entity {entity_id} not found")
        return attrs.get("attributes", {})

    @staticmethod
    def pick(v, *keys, default=None):
        for k in keys:
            if isinstance(v, dict) and k in v and v[k] not in (None, ""):
                return v[k]
        return default

    # -------------------------
    # Math helpers
    # -------------------------
    @staticmethod
    def fmt_int(x):
        try:
            return int(float(x))
        except Exception:
            return None

    @staticmethod
    def now_utc_ts():
        return datetime.now(timezone.utc).timestamp()

    def minutes_left(self, eta_ts):
        if eta_ts is None:
            return None
        diff = float(eta_ts) - self.now_utc_ts()
        return int(diff // 60)

    @staticmethod
    def fmt_hm(minutes):
        if minutes is None:
            return None
        if minutes < 0:
            minutes = 0
        h = minutes // 60
        m = minutes % 60
        return f"{h}:{m:02d}" if h > 0 else f"0:{m:02d}"

    @staticmethod
    def haversine_km(lat1, lon1, lat2, lon2):
        R = 6371.0
        p1, p2 = math.radians(lat1), math.radians(lat2)
        dlat = math.radians(lat2 - lat1)
        dlon = math.radians(lon2 - lon1)
        a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
        return 2 * R * math.asin(math.sqrt(a))

    @staticmethod
    def bearing_deg(lat1, lon1, lat2, lon2):
        y = math.sin(math.radians(lon2 - lon1)) * math.cos(math.radians(lat2))
        x = math.cos(math.radians(lat1)) * math.sin(math.radians(lat2)) - math.sin(
            math.radians(lat1)
        ) * math.cos(math.radians(lat2)) * math.cos(math.radians(lon2 - lon1))
        return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0

    @staticmethod
    def predict_latlon(lat, lon, heading_deg, speed_kt, dt_s):
        if lat is None or lon is None:
            return lat, lon
        if heading_deg is None or speed_kt is None or dt_s <= 0:
            return lat, lon
        try:
            lat = float(lat)
            lon = float(lon)
            heading_deg = float(heading_deg) % 360.0
            speed_kt = float(speed_kt)
        except Exception:
            return lat, lon

        v_km_s = (speed_kt * 1.852) / 3600.0
        d_km = v_km_s * dt_s
        hdg = math.radians(heading_deg)
        north_km = d_km * math.cos(hdg)
        east_km = d_km * math.sin(hdg)
        dlat = north_km / 111.32
        denom = 111.32 * math.cos(math.radians(lat))
        dlon = (east_km / denom) if abs(denom) > 1e-6 else 0.0
        return lat + dlat, lon + dlon

    # -------------------------
    # Fonts
    # -------------------------
    def get_fonts(self):
        candidates = [p for p in [self.font_file] if p] + [
            "/homeassistant/fonts/DejaVuSansMono.ttf",
            "/homeassistant/fonts/DejaVuSans.ttf",
            "/homeassistant/fonts/RobotoMono-Regular.ttf",
            "/homeassistant/fonts/Roboto-Regular.ttf",
        ]
        font_path = next((p for p in candidates if os.path.exists(p)), None)
        if not font_path:
            try:
                # Pillow >= 10.1 ships a scalable default font
                return tuple(ImageFont.load_default(size) for size in (18, 14, 12, 10))
            except TypeError:
                f = ImageFont.load_default()
                return f, f, f, f
        try:
            return (
                ImageFont.truetype(font_path, 18),
                ImageFont.truetype(font_path, 14),
                ImageFont.truetype(font_path, 12),
                ImageFont.truetype(font_path, 10),
            )
        except Exception:
            f = ImageFont.load_default()
            return f, f, f, f

    @staticmethod
    def text_outlined(d, xy, s, font, fill, stroke=1):
        """Text with a black outline - readable on top of rain."""
        try:
            d.text(xy, s, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
        except TypeError:
            # very old Pillow / bitmap fonts without stroke support
            d.text(xy, s, font=font, fill=fill)

    # -------------------------
    # Airline logos (local)
    # -------------------------
    @staticmethod
    def safe_code(code):
        if not code:
            return None
        c = str(code).strip().upper()
        if re.fullmatch(r"[A-Z0-9]{2,4}", c):
            return c
        return None

    @staticmethod
    def infer_airline_icao_from_callsign(cs):
        if not cs:
            return None
        m = re.match(r"^([A-Z]{3})", cs.strip().upper())
        return m.group(1) if m else None

    def fetch_logo_local(self, icao, iata):
        icao = self.safe_code(icao)
        iata = self.safe_code(iata)
        candidates = []
        if icao:
            candidates += [os.path.join(self.local_logo_dir, f"{icao}.{ext}") for ext in ("png", "jpg", "jpeg", "webp")]
        if iata:
            candidates += [os.path.join(self.local_logo_dir, f"{iata}.{ext}") for ext in ("png", "jpg", "jpeg", "webp")]
        for path in candidates:
            if os.path.exists(path):
                try:
                    return Image.open(path).convert("RGBA")
                except Exception:
                    pass
        return None

    @staticmethod
    def paste_with_halo(canvas, im, ox, oy):
        """Paste an image with a 1 px black halo (from its alpha channel) underneath."""
        alpha = im.split()[-1]
        halo = alpha.filter(ImageFilter.MaxFilter(3))
        canvas.paste((0, 0, 0), (ox - 0, oy - 0), halo)
        canvas.paste(im, (ox, oy), im)

    def paste_logo(self, canvas, logo, x, y, size, halo=False):
        if logo is None:
            return
        im = logo.copy()
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
        ox = x + (size - im.size[0]) // 2
        oy = y + (size - im.size[1]) // 2
        if halo:
            self.paste_with_halo(canvas, im, ox, oy)
        else:
            canvas.paste(im, (ox, oy), im)

    # -------------------------
    # Vehicle icons
    # -------------------------
    def load_icon(self, vehicle):
        vehicle = vehicle if vehicle in ("plane", "heli", "glider") else "plane"
        if vehicle in self._icon_cache:
            return self._icon_cache[vehicle]
        path = os.path.join(self.vehicle_icon_dir, f"{vehicle}.png")
        if os.path.exists(path):
            try:
                im = Image.open(path).convert("RGBA")
                self._icon_cache[vehicle] = im
                return im
            except Exception:
                self._icon_cache[vehicle] = None
                return None
        self._icon_cache[vehicle] = None
        return None

    @staticmethod
    def tint_icon(icon_rgba, color_rgb):
        if icon_rgba is None:
            return None
        r, g, b = color_rgb
        rgb = icon_rgba.convert("RGB")
        lum = ImageOps.grayscale(rgb)
        alpha = icon_rgba.split()[-1]
        tint = Image.new("RGBA", icon_rgba.size, (r, g, b, 255))
        tint.putalpha(lum)
        out = Image.new("RGBA", icon_rgba.size, (0, 0, 0, 0))
        out = Image.alpha_composite(out, tint)
        out.putalpha(alpha)
        return out

    def paste_icon(self, canvas, vehicle, x, y, size, color_rgb, halo=False, heading=None):
        icon = self.load_icon(vehicle)
        if icon is None:
            return False
        icon = self.tint_icon(icon, color_rgb)
        if icon is None:
            return False
        im = icon.copy()
        if heading is not None and self.rotate_icons:
            # The icon points up (0 degrees = north). PIL rotates counter-clockwise, headings
            # count clockwise -> negative. Rotate at full size, then shrink = cleaner edges.
            try:
                im = im.rotate(-float(heading), resample=Image.Resampling.BICUBIC, expand=False)
            except Exception:
                pass
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
        ox = x + (size - im.size[0]) // 2
        oy = y + (size - im.size[1]) // 2
        if halo:
            self.paste_with_halo(canvas, im, ox, oy)
        else:
            canvas.paste(im, (ox, oy), im)
        return True

    # -------------------------
    # Type + color logic
    # -------------------------
    def vs_color(self, vs_fpm):
        if vs_fpm is None:
            return (0, 220, 100), (0, 140, 70)
        if vs_fpm >= self.vs_climb_fpm:
            return (0, 255, 120), (0, 160, 80)
        if vs_fpm <= self.vs_desc_fpm:
            return (255, 80, 80), (180, 40, 40)
        return (255, 210, 80), (160, 120, 40)

    @staticmethod
    def classify_vehicle(aircraft_code, aircraft_model):
        code = (aircraft_code or "").strip().upper()
        model = (aircraft_model or "").strip().lower()
        if "helicopter" in model or "hubschrauber" in model:
            return "heli"
        if any(k in model for k in ["glider", "sailplane", "segelflug", "segler"]):
            return "glider"
        if code in ("R44", "R66", "B06", "B07", "S76", "A139", "A169", "A109", "EC35", "EC45", "AS50", "AS55", "H145", "H135"):
            return "heli"
        if code in ("GLID", "GLDR"):
            return "glider"
        return "plane"

    # -------------------------
    # UI helpers
    # -------------------------
    @staticmethod
    def draw_box(draw, x1, y1, x2, y2, outline=(10, 70, 30), w=2):
        draw.rectangle((x1, y1, x2, y2), outline=outline, width=w)

    @staticmethod
    def draw_dot(draw, x, y, fill, outline):
        # black halo so the dot stays visible on top of rain
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(0, 0, 0))
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=fill, outline=outline)

    # -------------------------
    # Rain radar (RainViewer)
    # -------------------------
    def _rain_meta(self):
        """Host, path and timestamp of the newest radar frame (cached)."""
        now = time.time()
        if self._rain_meta_cache and (now - self._rain_meta_ts) < self.rain_meta_refresh:
            return self._rain_meta_cache
        r = self._http.get(RAINVIEWER_API, timeout=10)
        r.raise_for_status()
        j = r.json()
        past = (j.get("radar") or {}).get("past") or []
        if not past or not j.get("host"):
            return None
        newest = past[-1]
        self._rain_meta_cache = (j["host"], newest["path"], int(newest["time"]))
        self._rain_meta_ts = now
        return self._rain_meta_cache

    def _fetch_rain_tile(self, host, path, z, x, y):
        n = 2 ** z
        if y < 0 or y >= n:
            return None
        x %= n
        S = self.rain_tile_size
        url = f"{host}{path}/{S}/{z}/{x}/{y}/{self.rain_color}/{self.rain_smooth}_{self.rain_snow}.png"
        r = self._http.get(url, timeout=10)
        if r.status_code != 200:
            return None
        return Image.open(io.BytesIO(r.content)).convert("RGBA")

    def _build_rain_layer(self, host, path, hlat, hlon):
        """
        Cuts the square (home +/- radius_km) out of the Web Mercator tiles and scales it
        to the radar circle. Returns (RGB image, alpha mask), both 2*RMAX x 2*RMAX.
        """
        z = self.rain_zoom
        S = self.rain_tile_size
        N = (2 ** z) * S  # world width in pixels

        lat_r = math.radians(hlat)
        px = (hlon + 180.0) / 360.0 * N
        py = (1.0 - math.log(math.tan(math.pi / 4 + lat_r / 2)) / math.pi) / 2.0 * N

        km_per_px = EARTH_CIRC_KM * math.cos(lat_r) / N
        r_src = self.radius_km / km_per_px

        x0, y0, x1, y1 = px - r_src, py - r_src, px + r_src, py + r_src
        tx0, ty0 = int(math.floor(x0 / S)), int(math.floor(y0 / S))
        tx1, ty1 = int(math.floor(x1 / S)), int(math.floor(y1 / S))

        mosaic = Image.new("RGBA", ((tx1 - tx0 + 1) * S, (ty1 - ty0 + 1) * S), (0, 0, 0, 0))
        got = 0
        for tx in range(tx0, tx1 + 1):
            for ty in range(ty0, ty1 + 1):
                tile = self._fetch_rain_tile(host, path, z, tx, ty)
                if tile is None:
                    continue
                if tile.size != (S, S):
                    tile = tile.resize((S, S), Image.Resampling.BILINEAR)
                mosaic.paste(tile, ((tx - tx0) * S, (ty - ty0) * S))
                got += 1
        if got == 0:
            return None

        D = 2 * RMAX
        box = (x0 - tx0 * S, y0 - ty0 * S, x1 - tx0 * S, y1 - ty0 * S)
        crop = mosaic.resize((D, D), Image.Resampling.BILINEAR, box=box)

        r, g, b, a = crop.split()
        rgb = Image.merge("RGB", (r, g, b))
        # darken the rain so the bright aircraft colors stand out
        rgb = ImageEnhance.Brightness(rgb).enhance(self.rain_brightness)
        a = a.point(lambda v: int(v * self.rain_opacity))

        # clip to the radar circle
        mask = Image.new("L", (D, D), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, D - 1, D - 1), fill=255)
        a = ImageChops.multiply(a, mask)
        return rgb, a

    def get_rain_layer(self, hlat, hlon):
        """Rain layer - reloaded only when RainViewer has a new frame."""
        try:
            meta = self._rain_meta()
            if meta is not None:
                host, path, ts = meta
                key = (path, round(hlat, 4), round(hlon, 4), self.radius_km)
                if key != self._rain_key:
                    layer = self._build_rain_layer(host, path, hlat, hlon)
                    if layer is not None:
                        self._rain_layer, self._rain_ts, self._rain_key = layer, ts, key
                        self.log(f"Rain radar updated ({datetime.fromtimestamp(ts).strftime('%H:%M')})")
        except Exception as e:
            self.log(f"Rain radar not available: {e}", level="WARNING")

        if self._rain_ts and (time.time() - self._rain_ts) > self.rain_max_age:
            return None, None  # too old -> better no rain than wrong rain
        return self._rain_layer, self._rain_ts

    # -------------------------
    # Render
    # -------------------------
    def build_radar_background(self, rain_layer=None, rain_ts=None):
        """Static part of the radar image (built once per run, copied for every frame)."""
        f_big, f_norm, f_small, f_tiny = self.fonts
        img = Image.new("RGB", (W, H), (0, 0, 0))

        if rain_layer is not None:
            rgb, alpha = rain_layer
            img.paste(rgb, (CX - RMAX, CY - RMAX), alpha)

        d = ImageDraw.Draw(img)
        now = datetime.now().strftime("%H:%M")
        d.text((6, 6), f"{self.title}  {now}", font=f_norm, fill=(0, 255, 120))

        d.ellipse((CX - RMAX, CY - RMAX, CX + RMAX, CY + RMAX), outline=(20, 70, 30), width=2)
        for rr in [RMAX / 3, 2 * RMAX / 3]:
            d.ellipse((CX - rr, CY - rr, CX + rr, CY + rr), outline=(15, 45, 15), width=1)
        d.line((CX - RMAX, CY, CX + RMAX, CY), fill=(15, 45, 15), width=1)
        d.line((CX, CY - RMAX, CX, CY + RMAX), fill=(15, 45, 15), width=1)
        self.text_outlined(d, (CX + 6, CY - RMAX + 2), "N", f_small, (0, 200, 90))
        self.text_outlined(d, (CX + RMAX - 52, CY - 10), f"{int(self.radius_km)}km", f_tiny, (0, 140, 70))

        d.text((6, 220), "RADAR", font=f_tiny, fill=(0, 140, 70))
        return img

    def render_radar(self, rows, hlat, hlon, background=None):
        f_big, f_norm, f_small, f_tiny = self.fonts
        img = background.copy() if background is not None else self.build_radar_background()
        d = ImageDraw.Draw(img)

        for r in rows:
            lat = r.get("lat")
            lon = r.get("lon")
            if lat is None or lon is None:
                continue
            dist = self.haversine_km(hlat, hlon, lat, lon)
            if dist > self.radius_km:
                continue
            brg = self.bearing_deg(hlat, hlon, lat, lon)
            rr = min(dist / self.radius_km, 1.0) * RMAX
            a = math.radians(brg)
            x = CX + math.sin(a) * rr
            y = CY - math.cos(a) * rr

            fill, out = self.vs_color(r.get("vs"))
            self.draw_dot(d, x, y, fill, out)

            bx = int(x) + 6
            by = int(y) - (self.logo_size_radar // 2)
            bx = max(6, min(bx, W - 6 - self.logo_size_radar - 70))
            by = max(26, min(by, H - 26 - self.logo_size_radar))

            if r.get("logo") is not None:
                self.paste_logo(img, r["logo"], bx, by, self.logo_size_radar, halo=True)
            else:
                ok = self.paste_icon(img, r.get("vehicle", "plane"), bx, by, self.icon_size_radar, fill,
                                     halo=True, heading=r.get("hdg"))
                if not ok:
                    d.rectangle((bx + 5, by + 5, bx + self.logo_size_radar - 5, by + self.logo_size_radar - 5), outline=(0, 0, 0), width=4)
                    d.rectangle((bx + 6, by + 6, bx + self.logo_size_radar - 6, by + self.logo_size_radar - 6), outline=fill, width=2)

            cs = (r.get("cs") or "----")[:8]
            self.text_outlined(d, (bx + self.logo_size_radar + 6, by - 2), cs, f_small, (230, 255, 240), stroke=2)

        return img

    def render_detail(self, r):
        f_big, f_norm, f_small, f_tiny = self.fonts
        img = Image.new("RGB", (W, H), (0, 0, 0))
        d = ImageDraw.Draw(img)

        GREEN = (0, 255, 120)
        SOFT = (190, 255, 215)
        DIM = (0, 160, 80)
        AMBER = (255, 200, 80)
        GRAY = (150, 170, 160)

        now = datetime.now().strftime("%H:%M")
        cs = (r.get("cs") or "----")[:12]
        airline = (r.get("airline_name") or "").strip()
        ac_code = (r.get("aircraft_code") or "").strip()
        ac_model = (r.get("aircraft_model") or "").strip()
        origin_city = (r.get("origin_city") or "").strip()
        dest_city = (r.get("dest_city") or "").strip()
        dest_iata = (r.get("dest_iata") or "").strip()
        dest_airport = (r.get("dest_airport_name") or "").strip()
        origin_iata = (r.get("origin_iata") or "").strip()

        dest = dest_city if dest_city else (dest_iata if dest_iata else "---")
        tleft = self.fmt_hm(r.get("min_left")) or "--:--"

        alt = r.get("alt")
        spd = r.get("spd")
        hdg = r.get("hdg")
        dist = r.get("dist")

        alt_txt = f"{alt} FT" if alt is not None else "--- FT"
        spd_txt = f"{spd} KT" if spd is not None else "--- KT"
        hdg_txt = f"{int(hdg):03d}\u00b0" if hdg is not None else "---\u00b0"
        dist_txt = f"{dist:>4.1f} KM" if dist is not None else "--.- KM"

        d.text((6, 6), cs, font=f_big, fill=GREEN)
        d.text((170, 10), now, font=f_small, fill=DIM)
        d.line((6, 32, 234, 32), fill=(10, 40, 20), width=2)

        fill, _ = self.vs_color(r.get("vs"))

        bx, by = 6, 38
        self.draw_box(d, bx, by, bx + self.logo_size_detail, by + self.logo_size_detail, outline=(10, 70, 30), w=2)

        if r.get("logo") is not None:
            self.paste_logo(img, r["logo"], bx, by, self.logo_size_detail)
        else:
            ok = self.paste_icon(img, r.get("vehicle", "plane"), bx + 6, by + 6, self.icon_size_detail, fill)
            if not ok:
                d.rectangle((bx + 14, by + 14, bx + self.logo_size_detail - 14, by + self.logo_size_detail - 14), outline=fill, width=2)

        tx = bx + self.logo_size_detail + 10
        d.text((tx, 38), (airline[:18] if airline else "AIRLINE ---"), font=f_norm, fill=SOFT)

        if ac_code and ac_model:
            ac_line = f"{ac_code}  {ac_model}"
        elif ac_code:
            ac_line = ac_code
        elif ac_model:
            ac_line = ac_model
        else:
            ac_line = "TYPE ---"
        d.text((tx, 56), ac_line[:22], font=f_small, fill=GRAY)

        if origin_city or origin_iata:
            if origin_city and origin_iata:
                origin_line = f"FROM {origin_city} ({origin_iata})"
            elif origin_city:
                origin_line = f"FROM {origin_city}"
            else:
                origin_line = f"FROM {origin_iata}"
            d.text((tx, 74), origin_line[:24], font=f_small, fill=(150, 190, 170))

        d.text((6, 110), "DEST", font=f_tiny, fill=DIM)
        d.text((46, 104), dest[:20], font=f_norm, fill=GREEN)
        if dest_airport:
            d.text((46, 122), dest_airport[:28], font=f_tiny, fill=(110, 130, 120))

        d.text((6, 142), "ETE", font=f_tiny, fill=DIM)
        d.text((46, 136), tleft, font=f_norm, fill=AMBER)

        py = 162
        self.draw_box(d, 6, py, 234, py + 56, outline=(10, 70, 30), w=2)
        d.text((14, py + 8), "ALT", font=f_tiny, fill=DIM)
        d.text((54, py + 4), alt_txt, font=f_norm, fill=SOFT)
        d.text((14, py + 32), "SPD", font=f_tiny, fill=DIM)
        d.text((54, py + 28), spd_txt, font=f_norm, fill=SOFT)
        d.text((140, py + 8), "HDG", font=f_tiny, fill=DIM)
        d.text((178, py + 4), hdg_txt, font=f_norm, fill=SOFT)
        d.text((140, py + 32), "DST", font=f_tiny, fill=DIM)
        d.text((178, py + 28), dist_txt, font=f_norm, fill=SOFT)
        d.text((6, 224), "FLIGHT DETAIL", font=f_tiny, fill=DIM)
        return img

    # -------------------------
    # Upload
    # -------------------------
    def upload_to_geekmagic(self, ip, filepath, filename_on_device="planes.gif"):
        url = f"http://{ip}/doUpload?dir=%2Fimage%2F"
        with open(filepath, "rb") as fh:
            files = {"file": (filename_on_device, fh, "application/octet-stream")}
            r = requests.post(url, files=files, timeout=20)
        r.raise_for_status()

    # -------------------------
    # Main
    # -------------------------
    def run(self, kwargs):
        try:
            home_attrs = self.ha_state_attrs(self.home_zone)
            hlat = float(home_attrs["latitude"])
            hlon = float(home_attrs["longitude"])

            fr_attrs = self.ha_state_attrs(self.fr24_entity)
            flights = fr_attrs.get("flights", []) or []

            rows = []
            for fobj in flights:
                lat = self.pick(fobj, "latitude")
                lon = self.pick(fobj, "longitude")
                if lat is None or lon is None:
                    continue
                lat = float(lat)
                lon = float(lon)

                dist = self.pick(fobj, "distance", "closest_distance")
                try:
                    dist = float(dist) if dist is not None else None
                except Exception:
                    dist = None
                if dist is None or dist > self.radius_km:
                    continue

                callsign = (self.pick(fobj, "callsign", "flight_number", default="----") or "----").strip().upper()
                alt = self.fmt_int(self.pick(fobj, "altitude"))
                hdg = self.fmt_int(self.pick(fobj, "heading"))
                spd = self.fmt_int(self.pick(fobj, "ground_speed"))
                vs = self.fmt_int(self.pick(fobj, "vertical_speed"))

                dest_city = self.pick(fobj, "airport_destination_city")
                dest_airport_name = self.pick(fobj, "airport_destination_name")
                dest_iata = self.pick(fobj, "airport_destination_code_iata")
                dest_city = str(dest_city).strip() if dest_city else None
                dest_airport_name = str(dest_airport_name).strip() if dest_airport_name else None
                dest_iata = str(dest_iata).strip().upper() if dest_iata else None

                origin_city = self.pick(fobj, "airport_origin_city")
                origin_airport_name = self.pick(fobj, "airport_origin_name")
                origin_iata = self.pick(fobj, "airport_origin_code_iata")
                origin_city = str(origin_city).strip() if origin_city else None
                origin_airport_name = str(origin_airport_name).strip() if origin_airport_name else None
                origin_iata = str(origin_iata).strip().upper() if origin_iata else None

                airline_name = self.pick(fobj, "airline", "airline_short")
                airline_icao = self.pick(fobj, "airline_icao")
                airline_iata = self.pick(fobj, "airline_iata")
                airline_name = str(airline_name).strip() if airline_name else None
                airline_icao = self.safe_code(airline_icao) or self.infer_airline_icao_from_callsign(callsign)
                airline_iata = self.safe_code(airline_iata)

                logo = self.fetch_logo_local(airline_icao, airline_iata)

                aircraft_model = self.pick(fobj, "aircraft_model")
                aircraft_code = self.pick(fobj, "aircraft_code")
                aircraft_model = str(aircraft_model).strip() if aircraft_model else None
                aircraft_code = str(aircraft_code).strip().upper() if aircraft_code else None
                vehicle = self.classify_vehicle(aircraft_code, aircraft_model)

                eta_ts = self.pick(fobj, "time_estimated_arrival")
                try:
                    eta_ts = float(eta_ts) if eta_ts is not None else None
                except Exception:
                    eta_ts = None
                min_left = self.minutes_left(eta_ts)

                rows.append({
                    "lat": lat, "lon": lon, "dist": dist, "cs": callsign,
                    "alt": alt, "hdg": hdg, "spd": spd, "vs": vs, "min_left": min_left,
                    "dest_city": dest_city, "dest_iata": dest_iata, "dest_airport_name": dest_airport_name,
                    "origin_city": origin_city, "origin_iata": origin_iata, "origin_airport_name": origin_airport_name,
                    "logo": logo, "airline_name": airline_name,
                    "aircraft_model": aircraft_model, "aircraft_code": aircraft_code, "vehicle": vehicle,
                })

            rows.sort(key=lambda x: x["dist"])
            rows = rows[: self.detail_count]

            # build the background (incl. rain) once and reuse it for all animation frames
            if self.rain_enabled:
                rain_layer, rain_ts = self.get_rain_layer(hlat, hlon)
            else:
                rain_layer, rain_ts = None, None
            background = self.build_radar_background(rain_layer, rain_ts)

            radar_frames = []
            frames_n = max(1, self.radar_anim_frames)
            dt = min((self.radar_ms / 1000.0) / frames_n, self.radar_anim_max_dt)

            for i in range(frames_n):
                t = i * dt
                pred = []
                for r in rows:
                    lat2, lon2 = self.predict_latlon(r.get("lat"), r.get("lon"), r.get("hdg"), r.get("spd"), t)
                    rr = dict(r)
                    rr["lat"] = lat2
                    rr["lon"] = lon2
                    pred.append(rr)
                radar_frames.append(self.render_radar(pred, hlat, hlon, background))

            radar_frame_ms = max(1, int(self.radar_ms / len(radar_frames)))

            frames = []
            durations = []
            for r in rows:
                for rf in radar_frames:
                    frames.append(rf)
                    durations.append(radar_frame_ms)
                frames.append(self.render_detail(r))
                durations.append(self.detail_ms)

            if not frames:
                frames = [self.render_radar([], hlat, hlon, background)]
                durations = [self.radar_ms]

            os.makedirs(os.path.dirname(self.gif_file), exist_ok=True)
            frames[0].save(
                self.gif_file, save_all=True, append_images=frames[1:],
                duration=durations, loop=0,
            )

            # write the still image atomically, so a camera never reads half an image
            if self.still_file:
                try:
                    os.makedirs(os.path.dirname(self.still_file), exist_ok=True)
                    tmp = self.still_file + ".tmp"
                    radar_frames[0].save(tmp, format="PNG")
                    os.replace(tmp, self.still_file)
                except Exception as e:
                    self.log(f"Could not write still image: {e}", level="WARNING")

            # copy of the GIF in www (atomic, so no half GIF is ever served)
            if self.www_gif_file:
                try:
                    os.makedirs(os.path.dirname(self.www_gif_file), exist_ok=True)
                    tmp = self.www_gif_file + ".tmp"
                    shutil.copyfile(self.gif_file, tmp)
                    os.replace(tmp, self.www_gif_file)
                except Exception as e:
                    self.log(f"Could not copy GIF to www: {e}", level="WARNING")

            # upload to every display - one offline display does not block the others
            ok, failed = [], []
            for ip in self.geekmagic_ips:
                try:
                    self.upload_to_geekmagic(ip, self.gif_file, filename_on_device="planes.gif")
                    ok.append(ip)
                except Exception as e:
                    failed.append(ip)
                    self.log(f"Upload to {ip} failed: {e}", level="WARNING")

            self.log(
                f"OK: {len(frames)} frames (radar anim {len(radar_frames)}), "
                f"rain={'yes' if rain_layer is not None else 'no'}, "
                f"uploaded to {', '.join(ok) or '-'}"
                + (f", FAILED: {', '.join(failed)}" if failed else "")
            )

        except Exception:
            self.error("ERROR:\n" + traceback.format_exc())
