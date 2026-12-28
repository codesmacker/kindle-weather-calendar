"""Generate one hourly image and add the requesting reader's battery in memory."""
import io
import math
import gzip
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import urllib.request, urllib.parse

from PIL import Image, ImageDraw, ImageFont
from station_common import EN, parse_line, tr

ASSETS = Path(__file__).parent / "assets"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = FONT.replace(".ttf", "-Bold.ttf")
DAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
ROOT = Path("/cache")
CALENDAR = Path("/data/termine.txt")
CITY = os.environ["CITY"].strip()
LAT, LON = float(os.environ["LAT"]), float(os.environ["LON"])
RADAR = os.getenv("RADAR","off") == "on"
if not CITY or not (-90<=LAT<=90 and -180<=LON<=180):
    raise ValueError("Invalid location")


US = os.getenv("UNITS", "metric") == "us"
ZONE = os.getenv("TZ", "UTC")
UNIT = "°F" if US else "°C"
WIND = "mph" if US else "km/h"

def number(value):
    return type(value) in (float, int) and math.isfinite(value)

def fmt(value):
    return f"{value:.0f}" if number(value) else "–"

def description(code):
    if not number(code) or code != int(code) or not 0 <= code <= 99:
        return "–"
    if code in (0, 1, 2, 3):
        return ["Klar", "Heiter", "Wolkig", "Bewölkt"][int(code)]
    if code in (45, 48):
        return "Nebel"
    if code in (71, 73, 75, 77, 85, 86):
        return "Schnee"
    if code >= 95:
        return "Gewitter"
    return "Schauer" if code >= 80 else "Regen"


def label_for(code):
    label = description(code)
    return tr(label, {"–":"–","Klar":"Clear","Heiter":"Fair","Wolkig":"Partly cloudy",
                      "Bewölkt":"Cloudy","Nebel":"Fog","Schnee":"Snow",
                      "Gewitter":"Thunderstorm","Schauer":"Showers","Regen":"Rain"}[label])


def mood(c):
    condition = description(c.get("weather_code"))
    if condition in ("Regen", "Schauer", "Gewitter"):
        return "rain"
    if condition == "Schnee" or (number(c.get("temperature_2m")) and c["temperature_2m"] <= (32 if US else 0)):
        return "cold"
    if c.get("is_day") and c.get("weather_code") in (0, 1):
        return "sun"
    return "normal"


def text(draw, x, y, label, size, width, bold=False):
    while True:
        font = ImageFont.truetype(BOLD if bold else FONT, size)
        if draw.textlength(label, font=font) <= width or size <= 19:
            break
        size -= 1
    if draw.textlength(label, font=font) > width:
        while label and draw.textlength(label+"…", font=font) > width:
            label = label[:-1]
        label += "…"
    draw.text((x, y), label, font=font, fill=0)


def appointments(im, now, lines):
    items = []
    for line in lines:
        event = parse_line(line)
        if not event:
            continue
        all_day = not event["time"]
        when = datetime.fromisoformat(event["date"] + "T" + (event["time"] or "00:00"))
        if when.date() < now.date() or (not all_day and when < now):
            continue
        items.append((when, all_day, event["title"], event["person"]))
    items.sort(key=lambda i: (i[0], not i[1], i[2].casefold()))
    p = ImageDraw.Draw(im)
    text(p, 534, 195, tr("Termine","Events"), 36, 490, True)
    if not items:
        text(p, 534, 272, tr("Keine anstehenden Termine","No upcoming events"), 25, 490)
    for i, (dt, day, title, who) in enumerate(items[:7]):
        y = 252 + i*113
        if i:
            p.line((534, y-14, 1024, y-14), fill=175, width=2)
        x = 534
        if who:
            tile = Image.open(ASSETS / (who+".png")).convert("L")
            im.paste(tile.resize((82, 82), Image.Resampling.LANCZOS), (529, y-8))
            x = 622
        label = dt.strftime(tr("%d.%m.","%d %b"))+" · "+(tr("Ganztägig","All day") if day else dt.strftime("%H:%M"))
        text(p, x, y, label, 25, 1024-x)
        text(p, x, y+31, title, 29, 1024-x, True)


def render(data, local_now, lines, stale, calendar_error=False):
    c, d = data["current"], data["daily"]
    now = datetime.fromisoformat(c["time"])
    dates = d["time"]
    local_date = local_now.date().isoformat()
    same_day = local_date in dates
    today = dates.index(local_date) if same_day else 0
    im = Image.new("L", (1072, 1448), 255)
    p = ImageDraw.Draw(im)
    text(p, 48, 35, CITY.upper(), 65, 340, True)
    text(p, 48, 115, now.strftime(tr("%d.%m.%Y · %H:%M","%Y-%m-%d · %H:%M")), 30, 340)
    im.paste(Image.open(ASSETS / (mood(c)+".png")).convert("L"), (405, 14))
    for y in (170, 1080, 1310):
        p.line((48, y, 1024, y), fill=0, width=3)
    p.line((503, 195, 503, 1056), fill=0, width=2)
    p.line((48, 450, 462, 450), fill=0, width=2)
    text(p, 48, 184, f"{fmt(c.get('temperature_2m'))} {UNIT}", 100, 415, True)
    hi, lo = d["temperature_2m_max"], d["temperature_2m_min"]
    text(p, 48, 286, (tr("Heute","Today") if same_day else now.strftime("%d.%m."))+f"   Max. {fmt(hi[today])}°   Min. {fmt(lo[today])}°", 28, 415, True)
    text(p, 48, 330, c.get("_radar_text") or label_for(c.get("weather_code")), 38, 415)
    text(p, 48, 390, tr("Gefühlt","Feels like")+f" {fmt(c.get('apparent_temperature'))} {UNIT}", 30, 415)
    risk = d["precipitation_probability_max"][today]
    values = [(tr("Luftfeuchtigkeit","Humidity"), f"{fmt(c.get('relative_humidity_2m'))} %"),
              (tr("Wind","Wind"), f"{fmt(c.get('wind_speed_10m'))} {WIND}"),
              (tr("Luftdruck","Pressure"), f"{fmt(c.get('pressure_msl'))} hPa"),
              (tr("Regenrisiko","Precipitation chance"), "–" if not number(risk) else f"{risk} %")]
    for i, (label, value) in enumerate(values):
        text(p, 48, 475+i*148, label, 34, 415)
        text(p, 48, 520+i*148, value, 48, 415, True)
    appointments(im, local_now, lines)
    text(p, 48, 1098, tr("5-Tage-Vorhersage","5-day forecast"), 40, 960, True)
    for j in range(5):
        i, x = today+1+j, 48+j*198
        try:
            date = datetime.fromisoformat(d["time"][i])
        except (ValueError,TypeError,IndexError):
            text(p,x,1158,"–",30,184)
            continue
        text(p, x, 1158, tr(DAYS[date.weekday()],date.strftime("%a"))+date.strftime(tr(" %d.%m."," %d %b")), 30, 184, True)
        text(p, x, 1206, label_for(d["weather_code"][i]), 23, 184)
        text(p, x, 1246, f"{fmt(hi[i])}° / {fmt(lo[i])}°", 31, 184)
    for x, key, sign in ((48, "sunrise", -1), (550, "sunset", 1)):
        p.arc((x, 1348, x+42, 1390), 180, 360, fill=0, width=4)
        p.line((x-4, 1369, x+46, 1369), fill=0, width=4)
        for dx in (-18, 0, 18):
            p.line((x+21+dx, 1340+abs(dx)//2, x+21+dx*1.35, 1331+abs(dx)//2), fill=0, width=3)
        p.line((x+65, 1337, x+65, 1369), fill=0, width=4)
        tip = 1353+sign*16
        p.line((x+54, tip-sign*12, x+65, tip, x+76, tip-sign*12), fill=0, width=4)
        text(p, x+95, 1331, (d[key][today] or "")[11:16] or "–", 34, 170, True)
    credit = "Open-Meteo" + (" · DWD / Bright Sky" if RADAR else "")
    text(p, 48, 1395, credit, 20, 470)
    if stale:
        text(p,534,1390,tr("Wetterdaten veraltet","Outdated weather data"),24,490,True)
    if calendar_error:
        text(p,534,1015,tr("Kalender nicht lesbar","Calendar unavailable"),23,490,True)
    return im


def clean(data):
    c = data["current"]
    d = data.get("daily") or {}
    fields = ("time","weather_code","temperature_2m_max","temperature_2m_min",
              "precipitation_probability_max","sunrise","sunset")
    daily = {k: (list(d.get(k) or [])+[None]*6)[:6] for k in fields}
    return dict(current=dict(c),daily=daily)

def _pw4_radar_read(data, now):
    pos = data["latlon_position"]
    x, y = (round(float(pos[k])) for k in ("x", "y"))
    values = {}
    for entry in data["radar"]:
        stamp = datetime.fromisoformat(entry["timestamp"].replace("Z","+00:00"))
        if not timedelta(0) <= now - stamp <= timedelta(minutes=20):
            continue
        source = entry.get("source","")
        if not source.startswith(("RADOLAN::RV::", "RADARCOMP::RV::")):
            continue
        run = datetime.fromisoformat(source.split("::")[-1].replace("Z","+00:00"))
        if stamp != run:
            continue
        grid = entry["precipitation_5"]
        if not (0 <= y < len(grid) and 0 <= x < len(grid[y])):
            continue
        v = grid[y][x]
        if type(v) is int and 0 <= v < 10000:
            values[stamp] = v
    if not values:
        raise ValueError("No matching observations")
    last = max(values)
    if now-last > timedelta(minutes=15):
        raise ValueError("Stale radar data")
    previous = values.get(last-timedelta(minutes=5))
    if previous is None:
        raise ValueError("Previous observation missing")
    return last, previous, values[last]

def _pw4_radar(data):
    try:
        c = data["current"]
        if not number(c.get("weather_code")):
            return data
        code = int(c["weather_code"])
        if code not in (0,1,2,3,51,53,55,61,63,65,80,81,82,71,73,75,77,85,86):
            return data
        params = dict(lat=round(LAT,3),lon=round(LON,3),distance=1000,format="plain")
        req = urllib.request.Request("https://api.brightsky.dev/radar?"+urllib.parse.urlencode(params),
                    headers={"Accept-Encoding":"gzip","User-Agent":"KindleWeatherStation/2.0"})
        with urllib.request.urlopen(req,timeout=8) as response:
            raw=response.read()
            if response.headers.get("Content-Encoding","").lower()=="gzip":
                raw=gzip.decompress(raw)
        last, prev, val = _pw4_radar_read(json.loads(raw),datetime.now(timezone.utc))
        wet = val >= 3 or (val > 0 and prev > 0)
        current=dict(c)
        temp=c.get("temperature_2m")
        if US and number(temp): temp=(temp-32)*5/9
        snow=code in (71,73,75,77,85,86)
        if wet:
            if snow:
                current["_radar_text"]=tr("Schnee möglich","Snow possible")
            elif not number(temp) or temp<=2:
                current.update(weather_code=3, _radar_text=tr("Schneeregen möglich","Mixed precipitation possible") if number(temp) and 0<temp<=2 else (tr("Schnee möglich","Snow possible") if number(temp) else tr("Niederschlag","Precipitation")))
            else:
                current.update(weather_code=61, _radar_text=tr("Regen","Rain"))
        elif val:
            current.update(weather_code=3, _radar_text=tr("Kaum Niederschlag","Trace precipitation"))
        elif code>3:
            current.update(weather_code=3, _radar_text=tr("Kein Niederschlag im Radar","No radar precipitation"))
        print("PW4 Radar DWD/Bright Sky",last.isoformat(),prev/100,val/100,
              "mm/5min",current.get("_radar_text","Model"),flush=True)
        return dict(data,current=current)
    except Exception as error:
        print("Radar unavailable, using forecast:",type(error).__name__,str(error) if isinstance(error,ValueError) else "",flush=True)
        return data

q=dict(latitude=LAT,longitude=LON,timezone=ZONE,temperature_unit="fahrenheit" if US else "celsius",wind_speed_unit="mph" if US else "kmh",forecast_days=6,current='temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,pressure_msl,wind_speed_10m,is_day',daily='weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset')
LOCATION=[LAT,LON,ZONE,EN,US,RADAR]
LOCK = threading.Lock()
LATEST = None
CACHE = {}
STORE = ROOT / "pw4-last.json"

def stamp(data):
    return datetime.fromisoformat(data["current"]["time"]).timestamp()

def install(data, persist=True):
    global LATEST
    data=clean(data)
    incoming = stamp(data)
    if incoming>time.time()+900:
        raise ValueError("Future timestamp")
    with LOCK:
        if LATEST and incoming<stamp(LATEST):
            raise ValueError("Older than cached weather")
        LATEST=data
        CACHE.clear()
    if persist:
        try:
            temp=STORE.with_suffix(".tmp")
            temp.write_text(json.dumps([LOCATION,data]),encoding="utf-8")
            temp.replace(STORE)
        except OSError as err:
            print("Weather cache:",err,flush=True)

def restore():
    if STORE.exists():
        try:
            location,data=json.loads(STORE.read_text(encoding="utf-8"))
            if location==LOCATION:
                install(data,False)
        except Exception as err:
            print("Cache skipped:",err,flush=True)

def update():
    failures=0
    while True:
        try:
            with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?"+urllib.parse.urlencode(q),timeout=15) as response:
                data=json.load(response)
            install(_pw4_radar(data) if RADAR else data)
            print("Forecast time",data["current"]["time"],flush=True)
            if time.time()-stamp(data)>=5400:
                raise ValueError("Data is stale")
            failures=0
        except Exception as err:
            failures+=1
            print("Weather request:",type(err).__name__,err,flush=True)
        delay=3600-time.time()%3600
        if failures:
            delay=min(delay,(15,60,300)[min(2,failures-1)])
        time.sleep(delay)

def picture(battery):
    with LOCK:
        if LATEST is None:
            return None
        now=datetime.now().replace(second=0,microsecond=0)
        stale=time.time()-stamp(LATEST)>=5400 or LATEST["current"]["time"][:10]!=now.date().isoformat()
        error=False
        try:
            raw=CALENDAR.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            raw=""
        except (UnicodeError,OSError):
            raw=""
            error=True
        key=(raw,now,stale,error)
        if CACHE.get("key")!=key:
            base=render(LATEST,now,raw.splitlines(),stale,error)
            CACHE.clear()
            CACHE.update(key=key,base=base)
        if CACHE.get("last",-1)!=battery:
            im=CACHE["base"].copy()
            if battery is not None:
                p=ImageDraw.Draw(im)
                font=ImageFont.truetype(BOLD,30)
                label=tr("Akku ","Battery ")+f"{battery} %"
                p.text((1024-p.textlength(label,font=font),50),label,font=font,fill=0)
            out=io.BytesIO()
            im.save(out,format="PNG")
            CACHE.update(last=battery,png=out.getvalue())
        return CACHE["png"]

class WeatherHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed=urllib.parse.urlsplit(self.path)
        if parsed.path not in ("/","/weather.png"):
            return self.send_error(404)
        value=urllib.parse.parse_qs(parsed.query).get("battery",[""])[0]
        battery=int(value) if len(value)<=3 and value.isascii() and value.isdigit() and int(value)<=100 else None
        try:
            png=picture(battery)
        except Exception as exc:
            print("Rendering error:",exc,flush=True)
            png=None
        if png is None:
            return self.send_error(503,"Image not ready")
        self.send_response(200)
        self.send_header("Content-Type","image/png")
        self.send_header("Content-Length",str(len(png)))
        self.send_header("Cache-Control","no-store")
        self.end_headers()
        if self.command=="GET":
            self.wfile.write(png)

    do_HEAD=do_GET

if __name__=="__main__":
    ROOT.mkdir(parents=True,exist_ok=True)
    restore()
    threading.Thread(target=update,daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0",8080),WeatherHandler).serve_forever()
