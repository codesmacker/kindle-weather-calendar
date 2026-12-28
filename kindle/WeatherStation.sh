#!/bin/sh

CONFIG=/mnt/us/weather-server.txt
URL="http://$(tr -d '\r\n' < "$CONFIG" 2>/dev/null):8088/weather.png"
FBINK="/var/local/kmc/kindlehf/bin/fbink"
INTERVAL=3600
WAKE_OFFSET=60

IMAGE="/mnt/us/weather.png"
TEMP="/mnt/us/weather-new.png"
LOG="/mnt/us/Auto-Wetter.log"
FIFO="/tmp/weather-events-$$"

LISTENER=""
SAVER_DISABLED=0
ORIGINAL_WIFI=""

LOCK=/tmp/kindle-weather-auto.lock
STATUSBAR_STOPPED=0
PILLOW_HIDDEN=0
LAST_OK=-1
LAST_ATTEMPT=-1
export TZ=UTC0

# One process owns the display and power settings.
if ! mkdir "$LOCK" 2>/dev/null; then
    owner=$(cat "$LOCK/pid" 2>/dev/null)
    case "$owner" in ''|*[!0-9]*) exit 1 ;; esac
    kill -0 "$owner" 2>/dev/null && exit 1
    rm -f "$LOCK/pid" && rmdir "$LOCK" && mkdir "$LOCK" || exit 1
fi
echo "$$" > "$LOCK/pid" || { rmdir "$LOCK"; exit 1; }
trap 'rm -f "$LOCK/pid"; rmdir "$LOCK"' EXIT
exec >> "$LOG" 2>&1

rotate_log() {
    if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -ge 262144 ]; then
        if mv -f "$LOG" "$LOG.old"; then
            exec >> "$LOG" 2>&1
        fi
    fi
}

log() {
    echo "$(date): $*"
}

cleanup() {
    trap "" INT TERM HUP
    if [ -n "$LISTENER" ]; then
        kill "$LISTENER" 2>/dev/null
    fi

    rm -f "$FIFO" "$TEMP"

    if [ "$SAVER_DISABLED" = "1" ]; then
        lipc-set-prop -s com.lab126.blanket load screensaver
    fi

    case "$ORIGINAL_WIFI" in
        0|1)
            lipc-set-prop -i com.lab126.cmd wirelessEnable "$ORIGINAL_WIFI"
            ;;
    esac

    if [ "$PILLOW_HIDDEN" = "1" ]; then
        lipc-set-prop -s com.lab126.pillow disableEnablePillow enable
    fi

    if [ "$STATUSBAR_STOPPED" = "1" ]; then
        /sbin/initctl start statusbar 2>/dev/null
    fi

    log "Station stopped"
    rm -f "$LOCK/pid"
    rmdir "$LOCK"
}

trap cleanup EXIT
trap 'exit 0' INT TERM HUP

hide_weather_chrome() {

    if lipc-set-prop -s com.lab126.pillow disableEnablePillow disable
    then
        PILLOW_HIDDEN=1
    fi

    if /sbin/initctl status statusbar 2>/dev/null | grep -q "start/running"
    then
        if /sbin/initctl stop statusbar
        then
            STATUSBAR_STOPPED=1
            log "Status bar hidden"
        fi
    fi
}

wifi_off() {
    for OFF_TRY in 1 2 3; do
        lipc-set-prop -i com.lab126.cmd wirelessEnable 0 || log "Wireless disable failed"
        sleep 1
        WIFI_STATE=$(lipc-get-prop com.lab126.cmd wirelessEnable 2>/dev/null)
        if [ "$WIFI_STATE" = 0 ]; then
            log "Wireless disabled (attempt $OFF_TRY)"
            return 0
        fi
    done
    log "WARNING: Wireless shutdown unconfirmed"
    return 1
}

update_weather() {
    log "Refreshing"

    BATTERY=$(lipc-get-prop com.lab126.powerd battLevel 2>/dev/null)
    REQUEST_URL="$URL"

    case "$BATTERY" in
        ''|*[!0-9]*)
            log "Battery unavailable"
            ;;
        *)
            if [ "$BATTERY" -le 100 ]; then
                REQUEST_URL="${URL}?battery=${BATTERY}"
                log "Battery: $BATTERY %"
            fi
            ;;
    esac

    lipc-set-prop -i com.lab126.cmd wirelessEnable 1 || log "Wireless enable failed"

    # Wait for a default route. Older devices can lack a readable routing table.
    for SECOND in 1 2 3 4 5; do
        sleep 1
        if [ -r /proc/net/route ] && grep -q '^[^[:space:]]*[[:space:]]*00000000[[:space:]]' /proc/net/route; then
            break
        fi
    done

    SUCCESS=0

    for TRY in 1 2 3
    do
        rm -f "$TEMP" || break
        if curl -f -sS --connect-timeout 4 --max-time 8 \
            "$REQUEST_URL" -o "$TEMP" &&
            [ "$(dd if="$TEMP" bs=8 count=1 2>/dev/null; printf .)" = "$(printf '\211PNG\r\n\032\n.')" ] &&
            [ "$(tail -c 8 "$TEMP" 2>/dev/null | dd bs=1 count=4 2>/dev/null)" = IEND ]
        then
            SUCCESS=1
            break
        fi

        log "Download failed, attempt $TRY"
        [ "$TRY" -eq 3 ] || sleep 3
    done

    wifi_off || :

    hide_weather_chrome

    if [ "$SUCCESS" = "1" ]; then
        if "$FBINK" -f -g "file=$TEMP"
        then
            if mv -f "$TEMP" "$IMAGE"; then
                log "Image updated and saved"
                return 0
            fi
            log "Save failed"
        else
            log "FBInk display failed"
        fi
    fi
    rm -f "$TEMP"
    return 1
}

show_cached() {
    if [ -s "$IMAGE" ] && "$FBINK" -f -g "file=$IMAGE"; then
        log "Showing cached image"
        return 0
    fi
    log "No usable image"
    return 1
}

current_slot() {
    echo $(( ($(date +%s) - WAKE_OFFSET) / INTERVAL ))
}

next_delay() {
    now=$(date +%s)
    slot_now=$(( (now - WAKE_OFFSET) / INTERVAL ))

    # Catch up if the device stayed awake past a scheduled refresh.
    # Do not perform network work during the readyToSuspend event.
    if [ "$slot_now" -gt "$LAST_ATTEMPT" ]; then
        echo 15
        return
    fi

    target=$(( (slot_now + 1) * INTERVAL + WAKE_OFFSET ))
    echo $((target - now))
}

refresh_if_due() {

    slot=$(current_slot)
    if [ "$slot" = "$LAST_ATTEMPT" ]; then
        if [ "$slot" = "$LAST_OK" ]; then
            log "Already refreshed"
        else
            log "Retry next hour"
        fi
        return
    fi
    LAST_ATTEMPT=$slot
    if update_weather; then
        LAST_OK=$slot
    else
        log "Update unsuccessful"
        show_cached || "$FBINK" -c "Weather image unavailable"
    fi
}

rotate_log
log "Station started, target UTC minute 01"
if ! printf '%s\n' "$URL" | grep -Eq '^http://[0-9]+[.][0-9]+[.][0-9]+[.][0-9]+:8088/weather[.]png$'; then
    log "Missing weather-server.txt or invalid server IP"
    exit 1
fi
for tool in curl dd tail grep wc lipc-get-prop lipc-set-prop lipc-wait-event mkfifo; do
    command -v "$tool" >/dev/null || { log "Missing: $tool"; exit 1; }
done
[ -x "$FBINK" ] || { log "FBInk missing"; exit 1; }
ORIGINAL_WIFI=$(lipc-get-prop com.lab126.cmd wirelessEnable)
case "$ORIGINAL_WIFI" in
    0|1) ;;
    *) log "Initial Wi-Fi state unknown, leaving Wi-Fi off" ;;
esac

if lipc-set-prop -s com.lab126.blanket unload screensaver
then
    SAVER_DISABLED=1
else
    log "Cannot unload screensaver"
    exit 1
fi

mkfifo "$FIFO" || exit 1

lipc-wait-event -m com.lab126.powerd \
goingToScreenSaver,readyToSuspend,wakeupFromSuspend,outOfScreenSaver \
> "$FIFO" &

LISTENER=$!

exec 3< "$FIFO"

refresh_if_due

while IFS= read -r EVENT <&3
do

    rotate_log
    log "$EVENT"

    case "$EVENT" in

        goingToScreenSaver*)
            hide_weather_chrome
            sleep 2
            show_cached || log "No image to redraw"
            ;;

        readyToSuspend*)
            ARMED=0
            for ARM_TRY in 1 2 3; do
                DELAY=$(next_delay)
                if lipc-set-prop -i com.lab126.powerd rtcWakeup "$DELAY"; then
                    ARMED=1
                    log "Wake timer requested: $DELAY seconds (attempt $ARM_TRY)"
                    break
                fi
            done
            [ "$ARMED" = 1 ] || log "ERROR: rtcWakeup failed"
            ;;

        wakeupFromSuspend*)
            hide_weather_chrome
            refresh_if_due
            ;;

        outOfScreenSaver*)
            log "Manual wake detected"
            exit 0
            ;;

    esac

done

log "ERROR: event stream ended"
exit 1
