#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
if [ "$(id -u)" = 0 ]; then
    echo "Run setup as the account that owns the project, without sudo." >&2
    exit 1
fi
read -rp 'Private IPv4 address of the server: ' ip
read -rp 'Location label: ' city
read -rp 'Latitude (decimal degrees): ' lat
read -rp 'Longitude (decimal degrees): ' lon
read -rp 'IANA time zone, e.g. Europe/London or America/New_York: ' zone
read -rp 'Language [en/de, default en]: ' lang
read -rp 'Units [metric/us, default metric]: ' units
read -rp 'Optional Bright Sky radar for Germany [on/off, default off]: ' radar
radar=${radar:-off}
case "$radar" in on|off) ;; *) echo "Enter on or off."; exit 1;; esac
lang=${lang:-en}
units=${units:-metric}
python3 - "$ip" "$city" "$lat" "$lon" "$zone" "$lang" "$units" <<'PY'
import ipaddress,sys,zoneinfo
ip,city,lat,lon,zone,lang,units=sys.argv[1:]
addr=ipaddress.IPv4Address(ip)
if not any(addr in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
    sys.exit('Use a private LAN IPv4 address.')
if len(city)>64 or not city.isprintable() or not city.strip() or any(c in city for c in "'#$\\") or not (-90<=float(lat)<=90 and -180<=float(lon)<=180):
    sys.exit('Invalid label or coordinates.')
if zone not in zoneinfo.available_timezones() or lang not in ('en','de') or units not in ('metric','us'):
    sys.exit('Check your time zone, language and units.')
PY
mkdir -p data cache
touch data/termine.txt
printf "LAN_IP=%s\nCITY='%s'\nLAT=%s\nLON=%s\nAPP_UID=%s\nAPP_GID=%s\nSTATION_ZONE=%s\nSTATION_LANG=%s\nSTATION_UNITS=%s\nSTATION_RADAR=%s\n" "$ip" "$city" "$lat" "$lon" "$(id -u)" "$(id -g)" "$zone" "$lang" "$units" "$radar" > .env
printf '%s\n' "$ip" > kindle/weather-server.txt
echo "Display: http://$ip:8088/weather.png"
echo "Calendar: http://$ip:8089/"
