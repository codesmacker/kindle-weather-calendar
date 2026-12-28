# Kindle Weather Station & Family Calendar

Turn a jailbroken Kindle Paperwhite into a battery-powered weather display for your home. A small Linux server retrieves weather hourly and renders a grayscale PNG with the latest calendar entries on request. The Kindle wakes, briefly enables Wi-Fi, downloads the image and displays it on its E Ink screen. Anyone on your trusted home network can add events from a phone or computer.

<img src="docs/preview.png" width="430" alt="Example of the English display with weather, a family calendar, a five-day forecast and battery level">

*Illustrative data. The battery percentage appears when the Kindle sends a reading.*

[Requirements](#1-check-compatibility) · [Server setup](#2-copy-the-project-to-your-server) · [Kindle setup](#6-copy-two-files-to-the-kindle) · [Troubleshooting](#10-troubleshooting)

## Features

- Current and apparent temperature, today's high and low, humidity, wind, pressure and precipitation probability
- Five additional forecast days, sunrise and sunset
- Two illustrated faces that react to cold, rain and sunshine
- Up to seven upcoming events with an optional time and an individual portrait
- Shared calendar editor with add, edit and delete controls
- English or German interface, metric or US temperature and wind units, configurable location and time zone
- Hourly operation, including overnight, with a cached image for connection failures
- Optional DWD precipitation radar via Bright Sky for Germany, with automatic fallback to the forecast
- Persistent forecast cache, stale-data warning and bounded retries for Wi-Fi and the wake timer

## Repository map

| Path | Purpose |
|---|---|
| `setup.sh` and `compose.yaml` | Local configuration and two separate containers |
| `server/weather.py` | Forecast retrieval, optional radar, caching and E Ink rendering |
| `server/termine_web.py` | Shared calendar web editor |
| `server/station_common.py` | Shared event reader and language selection |
| `server/assets/` | Generic illustrated avatars |
| `kindle/WeatherStation.sh` | Hourly Kindle client |
| `tests/` | Offline simulation and HTTP tests |

## 1. Check compatibility

**Start with a Kindle that already has a working jailbreak.** This guide starts after the jailbreak. You do not need KUAL, an SSH server on the Kindle or a separate Kindle calendar app.

| Component | Requirements |
|---|---|
| Kindle | Paperwhite 4, 10th generation (2018), portrait, 1072 × 1448. The reference device runs firmware 5.18.1. Other devices and firmware versions are unverified. |
| Jailbreak environment | A completed, compatible KindleModding Hotfix with library scriptlets and FBInk. An older jailbreak may lack these features. |
| Server | Always-on Linux computer or compatible NAS with Docker Engine, Docker Compose v2, Bash, Python 3.9+ and time zone data. |
| Network | A trusted private IPv4 LAN, a saved Kindle Wi-Fi connection and internet access on the server for Open-Meteo. |
| Setup computer | USB data cable, a browser and a way to transfer files. The examples use Windows, Bitvise SSH Client and FileZilla over SFTP. macOS and Linux work too. |

If your jailbreak requires a final **Run Hotfix** step, complete it according to the [Hotfix documentation](https://kindlemodding.org/kindle-hacking/hotfix.html). The script expects FBInk at `/var/local/kmc/kindlehf/bin/fbink` and uses the Kindle's existing power management tools. The repository does not include jailbreak installers or Kindle system binaries. Review scripts before running them on a jailbroken device.

> **Keep both services private.** This is a household project. It uses plain HTTP without user accounts. Anyone who can reach the ports can see the calendar, and anyone who can reach the editor can change it. Use a trusted network, restrict access at the network boundary and do not forward these ports to the internet. Publishing the source on GitHub does not require making your home server public.

## 2. Copy the project to your server

On GitHub, choose **Code → Download ZIP** and extract the archive. For a first installation, use an empty folder. If you already run an older weather station, back it up and avoid running two installations on ports 8088 and 8089.

Connect to the Linux server using SSH. In Bitvise, open **New terminal console**. Run the following commands as your normal Linux user.

```bash
mkdir -p "$HOME/kindle-weather"
echo "$HOME/kindle-weather"
hostname -I
```

1. In FileZilla, connect with SFTP using the same server and user.
2. Open the directory printed by the second command.
3. Upload the **contents** of the extracted project directory, including `server/`, `kindle/`, `compose.yaml` and `setup.sh`. Keep the folder structure intact.
4. Use binary transfer mode if your file transfer client changes line endings.
5. Find the server's LAN IPv4 address in the output from `hostname -I`. If it lists multiple addresses, check your router's device list. Do not select the Docker bridge address. A DHCP reservation helps keep the address stable.

Check the installation folder and tools.

```bash
cd "$HOME/kindle-weather"
ls -la
python3 --version
sudo docker version
sudo docker compose version
```

## 3. Install Docker if needed

Skip this section if Docker Engine and Compose v2 already work. On a fresh Ubuntu 24.04 LTS server with the Universe repository enabled, you can use the distribution packages.

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2 python3 tzdata
sudo systemctl enable --now docker
sudo docker compose version
```

For another distribution, follow the [Docker Engine installation guide](https://docs.docker.com/engine/install/) and [Compose plugin instructions](https://docs.docker.com/compose/install/linux/). Avoid mixing Ubuntu's Docker packages with an existing Docker CE installation. For a NAS, use its supported container runtime and a writable shared folder. These commands assume access to a Linux shell with Docker Compose.

## 4. Set your location and start the services

Run the setup script **without sudo** so the calendar files belong to your account.

```bash
cd "$HOME/kindle-weather"
bash setup.sh
```

The script asks eight questions. Replace these examples with your own values.

| Prompt | Example | Notes |
|---|---|---|
| Server IPv4 address | `192.168.10.42` | Private address of the Linux server, not the Kindle |
| Location label | `Bremen` | Short names fit best |
| Latitude | `53.08` | North is positive, south is negative |
| Longitude | `8.80` | East is positive, west is negative |
| Time zone | `Europe/Berlin` | Use an IANA zone such as `America/New_York` or `Asia/Kolkata` |
| Language | `en` | Press Enter for English or enter `de` for German |
| Units | `metric` | Enter `us` for °F and mph. Pressure remains in hPa. |
| Radar | `off` | Optional. Enter `on` for Germany if you want to send the location to Bright Sky as well. |

Use decimal points for coordinates. The label is display text only. The coordinates determine the forecast location. Choose the calendar's local time zone. You can list available names with `timedatectl list-timezones` on a systemd host.

The setup script creates a private forecast cache directory and writes `.env` and `kindle/weather-server.txt`, and creates `data/termine.txt` if missing. Running it again keeps existing events. Keep those three local files out of public repositories.

```bash
sudo docker compose config --quiet
sudo docker compose up -d --build
sudo docker compose ps
sudo docker compose logs --tail 30 weather
```

The first build downloads the Python base image, fonts and Pillow. Both services should show as running. If the build fails, check the logs before copying anything to the Kindle.

## 5. Verify the server in a browser

The setup script prints the two service URLs. Replace the sample IP below with the address you entered.

| URL | Expected result |
|---|---|
| `http://192.168.10.42:8088/weather.png` | Portrait weather image without a battery reading |
| `http://192.168.10.42:8088/weather.png?battery=75` | Same image with a simulated 75% reading |
| `http://192.168.10.42:8089/` | Family calendar editor |

Open both services on a phone connected to the same Wi-Fi as the Kindle. A brief HTTP 503 is normal while the server waits for its first forecast. If it persists, see [Troubleshooting](#10-troubleshooting).

## 6. Copy two files to the Kindle

Connect the Kindle by USB. Use FileZilla to download the two files from the **server's** `~/kindle-weather/kindle/` directory. The configuration file is generated during setup and is absent from the original ZIP.

| File | Destination on the Kindle |
|---|---|
| `WeatherStation.sh` | `documents/WeatherStation.sh` |
| `weather-server.txt` | `weather-server.txt` at the drive root, alongside the documents folder |

You can drag the files into place using your file manager. On Windows, if you downloaded both files into Downloads and your Kindle is drive E, you can instead use PowerShell.

```powershell
$Kindle = 'E:'
$Download = Join-Path $env:USERPROFILE 'Downloads'
Copy-Item "$Download\WeatherStation.sh" "$Kindle\documents\WeatherStation.sh"
Copy-Item "$Download\weather-server.txt" "$Kindle\weather-server.txt"
Get-Content "$Kindle\weather-server.txt"
```

The last line should print the server IP without a port or URL prefix. Check that the script has Unix LF line endings and no extra `.txt` extension. Do not format the Kindle or delete unrelated files.

## 7. Start the station and verify the first refresh

1. Safely eject the Kindle, then disconnect USB.
2. Open **Library** and select **WeatherStation** once. Clear any filters if it is hidden.
3. Wait for the first image. The script immediately attempts a download.
4. Leave the Kindle unplugged and allow it to sleep naturally. Avoid pressing the power button during the first test.
5. Check the displayed weather time over two refresh cycles. The image timestamp comes from the weather data. The battery percentage is read from the Kindle during each download.
6. To stop the station, wake the Kindle manually. The script exits when it receives the `outOfScreenSaver` event. To resume, open the script again. After a reboot, start it manually.

### How the hourly schedule works

The server requests weather at startup and then at the start of each UTC hour. When the Kindle prepares to suspend, the script requests a wake-up at minute 01 of the UTC hour. The actual display change may be several minutes later. In time zones with whole-hour offsets this is also local minute 01. In India, for example, the server refresh is scheduled at local minute 30 and the Kindle at minute 31. Forecasts and appointments use the configured local time zone. Kindle logs use UTC.

For each refresh, the script enables wireless, waits briefly, attempts up to three downloads, then disables wireless and draws the PNG. After failed downloads it tries the cached image and normally waits until the next hourly slot. After a failed request, the server retries after 15 seconds, 60 seconds and then every five minutes, or at the next hour if sooner. The Kindle checks that wireless was disabled and retries failed timer requests up to two additional times. There is no overnight pause. Battery life depends on the device, Wi-Fi signal and actual suspend behavior.

## 8. Manage your family calendar

Open port 8089 in a browser. Choose a date, optionally add a time, select a portrait and enter an event title. Save the event. A blank time creates an all-day event. Both household members can use the same address. Use **Edit** to change the date, person or title. **Delete** asks for confirmation.

The display lists up to seven upcoming events. Timed entries disappear on a refresh after their start time. All-day entries remain visible for that calendar day. Older events remain editable in the browser. The portraits next to events always use neutral expressions. The header faces change with the weather.

Saving writes to disk immediately. Reload the image URL to see the change in your browser. The Kindle will pick it up at the next hourly download. To refresh early, exit and reopen the Kindle script.

### Forecast and radar behavior

Open-Meteo supplies the model forecast and the daily precipitation probability. If enabled, [Bright Sky](https://brightsky.dev/) supplies DWD radar data for current conditions in Germany. Two recent five-minute observations are compared. Forecast frames are excluded. The code treats at least 0.03 mm in the latest interval or measurable precipitation in both intervals as a wet signal. This is a display heuristic. Radar coverage, timing and local conditions can differ from what you see outside. Snow and mixed precipitation are estimates. The daily forecast stays independent.

A missing field displays a dash. The last usable forecast is stored in `cache/` and can be restored after a restart. The server marks data as stale after 90 minutes or when the date changes. When the Kindle cannot reach the server at all, the cached screen cannot acquire a new warning. Check the timestamp on the screen.

## 9. Back up, update or move the station

Back up your calendar and configuration before making changes. These files contain private data.

```bash
cd "$HOME/kindle-weather"
backup="$HOME/kindle-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$backup"
cp -p .env data/termine.txt "$backup/"
```

To change your location, language, units or IP, run `bash setup.sh` again. To update the software, replace the project source files and keep your local `.env`, `cache/`, `data/` and `kindle/weather-server.txt`. Then run:

```bash
sudo docker compose up -d --build
sudo docker compose ps
```

If the IP changed, copy the new `weather-server.txt` to the Kindle. If the Kindle script changed, stop it before copying the replacement. Restart the script after ejecting the device.

To restore a backup from the same user and server, set `backup` to the directory you created, then run these commands from the project directory. This replaces the current calendar.

```bash
sudo docker compose down
cp -p "$backup/termine.txt" data/termine.txt
cp -p "$backup/.env" .env
sed -n 's/^LAN_IP=//p' .env > kindle/weather-server.txt
sudo docker compose up -d --build
```

When moving to another machine, restore the events and rerun setup as the new owner to regenerate the IP and user IDs.

## 10. Troubleshooting

Start with the server, then check the Kindle.

```bash
cd "$HOME/kindle-weather"
sudo docker compose ps
sudo docker compose logs --since 2h --tail 80 weather calendar
```

After a test cycle, connect USB and read the log from the Kindle drive. On Windows:

```powershell
Get-Content 'E:\Auto-Wetter.log' -Tail 100
```

| Symptom | Check |
|---|---|
| Script missing in Library | Confirm the Hotfix supports scriptlets, verify the documents folder and file extension, and clear Library filters. |
| No log | Check that the script starts and has LF line endings. Check the root of the correct USB drive. |
| FBInk missing | Verify the Hotfix build and expected binary path in section 1. |
| Image URL unreachable | Check the server IP, ports, Docker logs, firewall and Wi-Fi client isolation. Both devices need access to the same private network. |
| Persistent 503 | Check server internet access, DNS, clock, coordinates, time zone and weather logs. |
| Old image on Kindle | Compare the browser image first. Check for `readyToSuspend`, `Wake timer requested`, `wakeupFromSuspend`, `Download failed` and `Image updated`. An accepted wake request alone does not prove a successful wake. |
| Calendar cannot save | Reload the editor after container restarts. Confirm the setup user owns the data directory and can write to it. |
| Wi-Fi or status bar remains changed | Wake the device and let the script exit. If normal controls do not return, restart the Kindle and check the wireless setting. |
| Radar unavailable | Check that the radar option is enabled and the site is within coverage. A radar failure leaves the model forecast active. |
| Wireless shutdown unconfirmed | Read Auto-Wetter.log, check Wi-Fi manually and restart the device if necessary. |

## 11. Publish a clean source tree

Use a fresh copy. Keep the same folder structure, including the hidden `.github` folder, `.gitignore` and `.gitattributes`. Never upload your working server directory, a personal backup or the local configuration. Git ignore rules do not protect files uploaded manually through the website or files already tracked. Review your staged changes and choose a Git author email appropriate for public commits.

## 12. Uninstall

Stop the Kindle script, then remove the two files from section 6. If desired, remove only the station's generated `weather.png`, `weather-new.png`, `Auto-Wetter.log` and `Auto-Wetter.log.old` from the Kindle drive root. On the server:

```bash
cd "$HOME/kindle-weather"
sudo docker compose down
```

The bind-mounted calendar remains in `data/termine.txt`. Keep a private backup before deleting the project folder.

## Testing and scope

This repository consolidates a personal Paperwhite setup into a fresh installation. The public build was tested offline using sample forecasts, local HTTP requests and simulated Kindle events. The full Docker build, real network forecast retrieval and physical Kindle behavior still need verification on a target system. Other screen sizes, firmware versions and scripts that modify power management may require changes.

To run offline tests on Linux with Python 3.12, Pillow, DejaVu Sans and standard shell utilities, run these from the project root:

```bash
python3 tests/test_station.py
python3 tests/test_kindle.py
```

The three TimeoutError lines in the offline test simulate failed forecasts. The optional `--preview` flag on the first command regenerates the example PNG. The simulated Kindle test runs in temporary folders on a Linux computer, never on the Kindle.

## Credits and privacy

- Forecasts from [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Values are translated, rounded and rendered as an image. Review the [API documentation](https://open-meteo.com/en/docs) and [usage terms](https://open-meteo.com/en/terms) before deployment. This project targets personal, non-commercial use of the free endpoint.
- Open-Meteo receives the coordinates, time zone and forecast parameters. With radar on, Bright Sky also receives the coordinates rounded to three decimal places. Calendar entries and battery values are processed locally. Server logs can contain local IP addresses and battery values.
- Radar source: [Deutscher Wetterdienst](https://www.dwd.de/) via [Bright Sky](https://brightsky.dev/).
- [KindleModding Hotfix](https://github.com/KindleModding/Hotfix), [FBInk](https://github.com/NiLuJe/FBInk), [Pillow](https://python-pillow.org/) and [DejaVu Fonts](https://dejavu-fonts.github.io/) are independent projects with their own licenses.
- This is an independent community project, unaffiliated with Amazon. Never include personal calendar files, LAN configuration, logs or backups in a public commit.
