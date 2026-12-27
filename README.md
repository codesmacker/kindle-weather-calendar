# Kindle Weather & Family Calendar

Turn a jailbroken Kindle Paperwhite into a battery-powered weather display for your kitchen. See today's high and low, the next five days and your household's next seven events at a glance. Add appointments from any phone on your home network.

<img src="preview.png" width="370" alt="Sample London forecast with a five-day outlook, two weather-responsive faces and a family calendar">

*Example data. The header faces change with the weather. The calendar portraits identify each person's events.*

## How it works

A small server fetches forecasts from [Open-Meteo](https://open-meteo.com/) and draws a 1072 × 1448 grayscale PNG. The Kindle wakes, enables Wi-Fi, sends its battery percentage with the image request, then switches Wi-Fi off and displays the result. The calendar stays on your server. Editing an event requires no changes to the Kindle.

**The only Kindle prerequisite is a compatible jailbreak.** This project starts after jailbreaking. The reference setup is a Paperwhite 4 (10th generation, 2018), firmware 5.18.1, with SpiderCat, direct library scriptlets and bundled FBInk. No separate KUAL, MRPI or Kindle SSH setup is required on that configuration. Other jailbreaks may lack the script launcher, FBInk or Kindle power-management commands. Other models and firmware versions are unverified.

**Off the Kindle**, you need an always-on computer with [Docker Engine](https://docs.docker.com/engine/install/) and [Docker Compose](https://docs.docker.com/compose/install/), internet access for the forecast, a shared home Wi-Fi network and a USB data cable. The server can be a Linux PC, Raspberry Pi or compatible NAS running Linux containers. The instructions below use a Linux shell.

> **Private network only.** Both services use plain HTTP without accounts. Anyone who can reach the calendar can read, change or delete events. Restrict both ports to trusted devices. Do not forward them to the internet. Publishing the source code does not require making your home server public.

## 1. Get the project

On GitHub choose **Code → Download ZIP** and extract it. If the server is a separate machine, upload the extracted folder via SFTP, including the hidden file `.env.example`. Open a terminal in the folder containing `compose.yaml`. On Windows you can use FileZilla for SFTP and Bitvise for the shell.

```sh
docker --version
docker compose version
ls -a
hostname -I
```

Install Docker with the Compose plugin if either version check fails. If your account requires elevated Docker permissions, prefix the Docker commands with `sudo`. Select the server's LAN IPv4 address, not a Docker bridge address. A DHCP reservation keeps the address stable.

## 2. Choose your location

For a fresh installation, run the following commands.

```sh
cp .env.example .env
nano .env
```

Replace the example address with the actual address of the server. Use decimal coordinates and an IANA time zone for the location shown on the display. 
You can find out your data here: https://www.latlong.net/

```dotenv
LAN_IP=192.168.1.50
CITY=London
LAT=51.5072
LON=-0.1276
TZ=Europe/London
UNITS=metric
```

South and west are negative. Choose `metric` for °C and km/h or `imperial` for °F and mph. Pressure stays in hPa. The display and calendar use English, local dates and 24-hour time. Long city names and event titles are shortened to fit. The bundled font has limited coverage for non-Latin scripts.

In nano, press Ctrl+O, Enter and Ctrl+X. Keep your real `.env` private.

## 3. Start and verify the server

```sh
mkdir -p data
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail=30 weather calendar
```

Open these addresses from a second device on the same Wi-Fi, replacing the example IP.

| Address | Expected result |
| --- | --- |
| `http://192.168.1.50:8088/weather.png` | Weather image for your location |
| `http://192.168.1.50:8088/weather.png?battery=87` | Same image with a simulated 87% reading |
| `http://192.168.1.50:8089/` | Family calendar editor |

The first forecast may take a moment. A browser request without a battery value omits the indicator. If you see HTTP 503, check the weather logs and your coordinates, time zone and internet connection.

## 4. Add a calendar event

Open port 8089, choose the date, optionally enter a time, select a portrait and enter the title. Choose **Add event**. Leave the time blank for an all-day event. Use **Edit** or **Delete** to change an entry.

Reload the PNG to confirm. The server reads events on every image request. The Kindle picks up changes on its next refresh. Today's events stay eligible until midnight, including appointments that have already ended. Only the first seven entries from today onward fit. Older entries remain editable.

## 5. Configure the Kindle

1. Save your home Wi-Fi network on the Kindle. Confirm that your jailbreak supports launching shell scripts from the library. Review `Weather.sh` before running it with device privileges.
2. On your computer, open a copy of `Weather.sh` in a plain-text editor. Replace `SERVER_IP` in the URL with the same LAN address. Keep the port and path as shown below.

   ```sh
   URL="http://192.168.1.50:8088/weather.png"
   ```

3. Save as **Weather.sh** using UTF-8 without BOM and Unix LF line endings. On Windows, enable file extensions to avoid creating `Weather.sh.txt`.
4. Connect the Kindle over USB and copy the configured file into **documents** on the Kindle drive. Eject safely and unplug.
5. Turn the front light down, open **Weather** in the Kindle library and wait for the first image. Let the Kindle enter sleep normally. Keep it unplugged during the first hourly test.

The client expects FBInk at `/var/local/kmc/kindlehf/bin/fbink`. If your setup supplies it elsewhere, change `FBINK` to that executable's absolute path. A jailbreak without scriptlet support needs a compatible launcher. No jailbreak or third-party executable is bundled here.

## 6. Check the first automatic refresh

The server requests a forecast on startup and at the top of each UTC hour. It retries failed forecasts after five minutes. The Kindle makes an immediate first attempt, then requests a wake at **one minute past each UTC hour**, including overnight. In half-hour and quarter-hour time zones the local minute will differ. Actual wake-up and Wi-Fi connection may take longer.

The time under the city is the forecast's local data timestamp. It can differ from the download time. Check actual requests with:

```sh
docker compose logs --since 2h weather
```

After two refreshes, connect via USB and inspect `Weather.log` at the root of the Kindle drive. Look for `Wake requested`, `wakeupFromSuspend` and `Image displayed and saved`. A wake request alone does not confirm a successful wake. The log uses UTC.

**Stop or restart:** Manually wake the sleeping Kindle. The client exits on the Kindle's `outOfScreenSaver` event and attempts to restore the previous wireless and display settings. If the screen stays stuck, restart the Kindle. Launch **Weather** again after reboot. To uninstall, stop the client and remove `documents/Weather.sh`, `Weather.log` and the cached `weather.png` from the device.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Browser works but Kindle cannot connect | Check the URL, saved Wi-Fi, port 8088, firewall and guest-network isolation. |
| No library entry or no log | Check the file extension, LF endings and your jailbreak's scriptlet launcher. |
| Missing tool or FBInk error | Read the first log lines. The client checks curl, dd, mkfifo and the Kindle LIPC tools. |
| Old image remains | The client tries up to three downloads per hourly slot and can redisplay its cached PNG. Compare the server timestamp and both logs. |
| No scheduled wake | Disconnect USB and check the log for `Wake request FAILED`. |
| High battery drain | Verify sleep events, front light and Wi-Fi shutdown. Measure over several days before estimating runtime. |

## Maintenance and privacy

- Back up `data/events.txt` and `.env` privately. The server caches forecast data in `data/forecast.json`. The latter contains location details. Never commit your data directory, configured Kindle script, personal screenshots or logs.
- The forecast request sends coordinates and weather settings to Open-Meteo. The image endpoint receives the battery reading locally. HTTP access logs may include that value and device addresses.
- After changing the location, run `docker compose up -d`. After changing Python code, run `docker compose up -d --build`. Use `docker compose down` to stop both containers. The host data directory remains.
- This is a standalone English edition. If you already run an older version, back it up and test this edition separately. The earlier German appointment file is not imported automatically. Avoid port or Compose project name conflicts.

## Development and credits

Run `python demo.py` from the project directory with Python 3.12, Pillow, time zone data and DejaVu Sans installed at the paths used by `weather.py`. It regenerates the sample preview with a temporary calendar. Use the example location and metric units. Check the client with `sh -n Weather.sh`.

Weather data by [Open-Meteo](https://open-meteo.com/), adapted into a dashboard under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Review the [API terms](https://open-meteo.com/en/terms) for your usage. Display rendering uses [Pillow](https://python-pillow.org/) and [FBInk](https://github.com/NiLuJe/FBInk). This independent project is unaffiliated with Amazon.
