"""Offline demo. Never reads or writes your own calendar."""
from datetime import date,timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import events
import weather

start=date(2030,4,12)
days=[(start+timedelta(days=i)).isoformat() for i in range(6)]
example=dict(current=dict(time=days[0]+"T12:00",temperature_2m=14,apparent_temperature=12,
            weather_code=2,is_day=1,relative_humidity_2m=68,wind_speed_10m=13,pressure_msl=1019),
            daily=dict(time=days,temperature_2m_max=[17,18,14,13,16,19],temperature_2m_min=[7,8,6,5,7,9],
            precipitation_probability_max=[20],weather_code=[2,1,61,3,2,0],
            sunrise=[days[0]+"T06:12"],sunset=[days[0]+"T19:51"]))
if __name__=="__main__":
    with TemporaryDirectory() as folder:
        events.FILE=Path(folder)/"events.txt"
        for i,title in enumerate(["Garden club","Bike repair","Family lunch","Piano lesson","Library books"]):
            events.update("add","",days[i],["15:00","09:15","12:30","17:00",""][i],title,["Woman","Man"][i%2])
        weather.render(example,87,days[0]).save("preview.png")
        first=events.parse_line(events.read_lines()[0])
        events.update("edit",first["id"],days[0],"","Test","Man")
        changed=events.parse_line(next(x for x in events.read_lines() if x.endswith("|Test")))
        events.update("delete",changed["id"],"","","","")
        assert len(events.read_lines())==4
        for code in (0,61,71,95):
            example["current"]["weather_code"]=code
            assert weather.render(example,100,days[0]).size==(1072,1448)
