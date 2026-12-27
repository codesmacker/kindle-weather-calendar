"""One grayscale dashboard per request, one forecast per hour."""
import io
import json
import os
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont
from events import read_lines, parse_line

CITY = os.getenv("CITY", "London")
ZONE = ZoneInfo(os.getenv("TZ", "Europe/London"))
IMPERIAL = os.getenv("UNITS") == "imperial"
UNIT = "F" if IMPERIAL else "C"
CACHE = Path("data/forecast.json")
QUERY = urlencode(dict(
    latitude=os.getenv("LAT", "51.5072"), longitude=os.getenv("LON", "-0.1276"),
    timezone=ZONE.key, forecast_days=6,
    temperature_unit="fahrenheit" if IMPERIAL else "celsius",
    wind_speed_unit="mph" if IMPERIAL else "kmh",
    current="temperature_2m,apparent_temperature,relative_humidity_2m,pressure_msl,wind_speed_10m,weather_code,is_day",
    daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code,sunrise,sunset"))
latest = None


def update():
    global latest
    while True:
        try:
            with urlopen("https://api.open-meteo.com/v1/forecast?" + QUERY, timeout=25) as response:
                data = json.load(response)
            render(data)
            temp = CACHE.with_suffix(".tmp")
            temp.write_text(json.dumps([QUERY, data]))
            temp.replace(CACHE)
            latest = data
            delay = 3600 - time.time() % 3600
        except Exception as error:
            print("Forecast error:", error, flush=True)
            delay = 300
        time.sleep(delay)


def condition(code):
    if code in (0, 1, 2, 3):
        return ["Clear", "Mainly clear", "Partly cloudy", "Overcast"][code]
    if code in (45, 48):
        return "Fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "Snow"
    if 51 <= code <= 57:
        return "Drizzle"
    if 61 <= code <= 67:
        return "Rain"
    if 80 <= code <= 82:
        return "Showers"
    return "Storm" if code >= 95 else "Unknown"


def render(data, battery=None, today=None):
    today = today or datetime.now(ZONE).date().isoformat()
    c, d = data["current"], data["daily"]
    im = Image.new("L", (1072, 1448), 255)
    pen = ImageDraw.Draw(im)

    def label(x, y, value, size, width, bold=False):
        name = "DejaVuSans-Bold" if bold else "DejaVuSans"
        value = str(value)
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/" + name + ".ttf", size)
        if pen.textlength(value, font=font) > width:
            while value and pen.textlength(value+"…", font=font) > width:
                value = value[:-1]
            value += "…"
        pen.text((x, y), value, 0, font)

    def face(name, x, y, w, h):
        with Image.open("faces/"+name+".png") as file:
            tile = file.convert("RGBA").resize((w,h), Image.Resampling.LANCZOS)
            im.paste(tile.convert("L"), (x,y), tile.getchannel("A"))

    for y in (170,1080,1310):
        pen.line((48,y,1024,y),0,3)
    pen.line((503,194,503,1056),0,2)
    pen.line((48,450,479,450),0,2)
    label(48,28,CITY.upper(),53,400,True)
    label(48,105,c["time"].replace("T","  "),29,410)
    if battery is not None:
        label(796,63,f"Battery {battery}%",29,232,True)
    temp = c["temperature_2m"]
    desc = condition(c["weather_code"])
    mood = "normal"
    if desc in ("Rain","Showers","Drizzle","Storm"):
        mood = "rain"
    elif desc == "Snow" or temp <= (32 if IMPERIAL else 0):
        mood = "cold"
    elif c["is_day"] and c["weather_code"] in (0,1):
        mood = "sun"
    face(mood,465,13,288,144)
    label(48,182,f"{round(temp)}°{UNIT}",94,440,True)
    high, low = d["temperature_2m_max"], d["temperature_2m_min"]
    label(48,299,f"High {round(high[0])}°    Low {round(low[0])}°",31,435,True)
    label(48,353,desc,33,433)
    label(48,397,f'Feels like {round(c["apparent_temperature"])}°{UNIT}',28,432)
    chance = d["precipitation_probability_max"][0]
    for i,(key,value) in enumerate([
        ("Humidity",str(c["relative_humidity_2m"])+"%"),
        ("Wind",str(round(c["wind_speed_10m"]))+(" mph" if IMPERIAL else " km/h")),
        ("Pressure",str(round(c["pressure_msl"]))+" hPa"),
        ("Precipitation today","—" if chance is None else str(chance)+"%")]):
        label(48,480+i*146,key,32,430)
        label(48,527+i*146,value,46,434,True)
    label(530,192,"Calendar",36,480,True)
    items = sorted((a for line in read_lines() if (a:=parse_line(line)) and a["date"]>=today),
                   key=lambda a:(a["date"],a["time"]))
    if not items:
        label(530,275,"No upcoming events",29,480)
    for i,e in enumerate(items[:7]):
        y=257+i*114
        if e["person"]:
            face(e["person"].lower(),525,y,86,86)
        label(620,y,e["date"]+"   "+(e["time"] or "All day"),24,405)
        label(620,y+36,e["title"],29,405,True)
        if i<min(6,len(items)-1):
            pen.line((530,y+99,1024,y+99),190,2)
    label(48,1097,"Five-day forecast",37,940,True)
    for i in range(1,6):
        x=48+(i-1)*198
        label(x,1160,date.fromisoformat(d["time"][i]).strftime("%a %d"),30,184,True)
        label(x,1207,condition(d["weather_code"][i]),24,184)
        label(x,1251,f"{round(high[i])}° / {round(low[i])}°",27,184,True)
    for x,k,arrow in [(48,"sunrise","↑"),(550,"sunset","↓")]:
        pen.arc((x,1344,x+44,1388),180,360,0,3)
        pen.line((x-5,1366,x+49,1366),0,3)
        pen.line((x+22,1331,x+22,1338),0,3)
        label(x+56,1327,arrow+" "+(d[k][0] or "")[11:16],34,308,True)
    label(48,1392,"Weather data by Open-Meteo.com · CC BY 4.0",23,960)
    return im


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        req = urlsplit(self.path)
        if req.path != "/weather.png":
            return self.send_error(404)
        if latest is None:
            return self.send_error(503,"Waiting for first forecast")
        level = parse_qs(req.query).get("battery",[""])[0]
        battery = int(level) if level.isdecimal() and len(level)<=3 and int(level)<=100 else None
        buf = io.BytesIO()
        render(latest,battery).save(buf,"PNG")
        self.send_response(200)
        self.send_header("Content-Type","image/png")
        self.send_header("Content-Length",str(buf.tell()))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        self.wfile.write(buf.getvalue())


if __name__ == "__main__":
    CACHE.parent.mkdir(exist_ok=True)
    if CACHE.exists():
        try:
            query, cached = json.loads(CACHE.read_text())
            if query == QUERY:
                render(cached)
                latest = cached
        except Exception as error:
            print("Ignoring unusable cache:",error)
    threading.Thread(target=update,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",8080),Handler).serve_forever()
