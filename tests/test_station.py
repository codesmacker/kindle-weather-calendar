"""Offline integration checks with synthetic data."""
import tempfile, io, json, os, time, gzip, threading
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
from urllib.request import urlopen
from urllib.parse import urlencode
from PIL import Image
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"server"))
os.environ.update(CITY="Bremen",LAT="53.08",LON="8.80")
import weather as m
import termine_web as w

def run(root):
    m.ROOT=root
    m.STORE=root/"cache.json"
    w.FILE=m.CALENDAR=root/"calendar.txt"
    def server(cls):
        http=w.ThreadingHTTPServer(("127.0.0.1",0),cls)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        return f"http://127.0.0.1:{http.server_port}/"
    base=server(w.Handler)
    day=datetime.now().date()
    def post(action,title="",hm="",p="Frau",key=""):
        form=dict(action=action,title=title,time=hm,date=str(day),person=p,original=key,token=w.TOKEN)
        with urlopen(base,urlencode(form).encode(),timeout=3) as r:
            assert r.status==200 and "saved=1" in r.url
    post("add","Akten")
    key=w.key(w.read_lines()[0])
    assert b'method="post" action="/"' in urlopen(base+'?edit='+key).read()
    post("edit","Sport","08:15","Mann",key)
    assert w.read_lines()==[f"{day} 08:15|@PW4:Mann|Sport"]
    post("delete",key=w.key(w.read_lines()[0]))
    assert not w.read_lines()
    try: w.update("add","",str(day),"","Test\u2028Teil","Mann")
    except ValueError: pass
    else: raise AssertionError("Unexpected line break")
    for i in range(7):post("add","Termin "+str(i),p="Frau" if i%2 else "Mann")
    now=datetime.now().isoformat(timespec='minutes')
    c=dict(time=now,weather_code=1,temperature_2m=46 if m.US else 8,relative_humidity_2m=67,pressure_msl=1015,wind_speed_10m=12,apparent_temperature=7,is_day=1)
    d=dict(current=c,daily=dict(time=[str(day+timedelta(days=i)) for i in range(6)],temperature_2m_max=[9]*6,temperature_2m_min=[2]*6,weather_code=[1,2,3,61,73,80],precipitation_probability_max=[30]*6,sunrise=[str(day)+'T08:00'],sunset=[str(day)+'T16:00']))
    assert m.picture(100) is None
    for code in (1,3,61,71):
        c["weather_code"]=code
        m.install(d)
        png=m.picture(100)
        assert Image.open(io.BytesIO(png)).size==(1072,1448)
        assert png!=m.picture(None)
    assert len({m.render(m.clean(dict(d,current=dict(c,weather_code=code))),datetime.now(),[],False).crop((365,5,700,166)).tobytes() for code in (1,3,61,71)})==4
    for name in c.keys()-{"time"}:
        m.install(dict(d,current=dict(c,**{name:None})))
        assert m.picture(0)
    m.install(dict(current={"time":now}))
    assert m.picture(10)
    m.install(d)
    m.LATEST=None
    m.restore()
    url=server(m.WeatherHandler)+'weather.png?battery=89'
    with urlopen(url) as r: assert r.read()==m.picture(89)
    with patch('time.time',return_value=time.time()+5401):
        assert m.picture(89) and m.CACHE["key"][2]
    # Exercise the successful fetch path without calling a remote weather service.
    with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(d).encode())), \
         patch.object(m,"RADAR",False), patch("time.sleep",side_effect=StopIteration) as sleep:
        m.LATEST=None
        try: m.update()
        except StopIteration: pass
        assert m.LATEST["current"]["time"]==now
        assert 0 < sleep.call_args.args[0] <= 3600
    assert w.parse_line("bad line") is None
    assert w.parse_line("2030-01-02T08:30|@PW4:Mann|Example")["time"]=="08:30"
    assert w.parse_line("2030-01-02|Example")["person"]==""
    print("Simulating three weather request timeouts")
    with patch('urllib.request.urlopen',side_effect=TimeoutError),patch('time.time',return_value=3603),patch('time.sleep',side_effect=[None,None,StopIteration]) as delay:
        try:m.update()
        except StopIteration:pass
        assert [x.args[0] for x in delay.call_args_list]==[15,60,300]
    radar_now=datetime.now(timezone.utc)
    def radar(temp,code,mm):
        if m.US: temp=temp*1.8+32
        records=[]
        for lag in (10,5,0):
            t=radar_now-timedelta(minutes=lag)
            source=t if lag else t-timedelta(minutes=5)
            records.append(dict(timestamp=t.isoformat(),source="RADARCOMP::RV::"+source.isoformat(),precipitation_5=[[mm if lag else 50]*3]*3))
        raw=json.dumps(dict(latlon_position=dict(x=1.0,y=1.0),radar=records)).encode()
        response=io.BytesIO(gzip.compress(raw))
        response.headers={"Content-Encoding":"gzip"}
        with patch("urllib.request.urlopen",return_value=response):
            return m._pw4_radar(dict(current=dict(temperature_2m=temp,weather_code=code)))["current"]
    assert radar(1,61,0)["weather_code"]==3
    assert radar(-1,71,3)["_radar_text"]==m.tr("Schnee möglich","Snow possible")
    assert radar(1,3,3)["_radar_text"]==m.tr("Schneeregen möglich","Mixed precipitation possible")
    assert radar(8,3,3)["weather_code"]==61
    assert radar(0,66,0)["weather_code"]==66
    if "--preview" in sys.argv:
        d["current"].update(time="2030-05-10T12:00",temperature_2m=18,
            weather_code=1,apparent_temperature=17,wind_speed_10m=14)
        d["daily"].update(time=[f"2030-05-{i:02}" for i in range(10,16)],
            temperature_2m_max=[21,22,18,17,19,23],temperature_2m_min=[9,11,10,7,8,12],
            sunrise=["2030-05-10T05:42"],sunset=["2030-05-10T20:51"])
        w.FILE.write_text("2030-05-11 09:30|@PW4:Frau|Farmers market\n2030-05-12|@PW4:Mann|Bike ride\n2030-05-14 18:00|@PW4:Frau|Choir rehearsal\n")
        class Clock(datetime):
            @classmethod
            def now(cls):
                return cls(2030,5,10,12,1)
        with patch.object(m,"datetime",Clock), patch("time.time",return_value=Clock.now().timestamp()):
            m.LATEST=None
            m.install(d,False)
            Path("docs/preview.png").write_bytes(m.picture(86))
    print("Server tests passed")

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as t:run(Path(t))
