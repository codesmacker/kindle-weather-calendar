#!/bin/sh

URL="http://SERVER_IP:8088/weather.png"
FBINK="/var/local/kmc/kindlehf/bin/fbink"
INTERVAL=3600
WAKE_OFFSET=60

IMAGE="/mnt/us/weather.png"
TEMP="/mnt/us/weather-new.png"
LOG="/mnt/us/Weather.log"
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
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 262144 ]; then
    mv -f "$LOG" "$LOG.old"
fi
exec >> "$LOG" 2>&1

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

    log "Stopped"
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

update_weather() {

    log "Refresh started"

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

    lipc-set-prop -i com.lab126.cmd wirelessEnable 1 || log "Wi-Fi enable failed"

    sleep 5

    SUCCESS=0

    for TRY in 1 2 3
    do
        rm -f "$TEMP" || break
        if curl -f -sS --connect-timeout 4 --max-time 8 \
            "$REQUEST_URL" -o "$TEMP" &&
            [ "$(dd if="$TEMP" bs=8 count=1 2>/dev/null; printf .)" = "$(printf '\211PNG\r\n\032\n.')" ]
        then
            SUCCESS=1
            break
        fi

        log "Download failed: attempt $TRY"
        [ "$TRY" -eq 3 ] || sleep 3
    done

    lipc-set-prop -i com.lab126.cmd wirelessEnable 0 || log "Wi-Fi disable failed"

    sleep 2

    hide_weather_chrome

    if [ "$SUCCESS" = "1" ]; then
        if "$FBINK" -f -g "file=$TEMP"
        then
            if mv -f "$TEMP" "$IMAGE"; then
                log "Image displayed and saved"
                return 0
            fi
            log "Save failed"
        else
            log "Display failed"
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
    log "No cached image"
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
            log "Already updated this hour"
        else
            log "Retries exhausted"
        fi
        return
    fi
    LAST_ATTEMPT=$slot
    if update_weather; then
        LAST_OK=$slot
    else
        log "Refresh failed"
        show_cached || "$FBINK" -c "Weather unavailable"
    fi
}

log "Weather started"
for tool in curl dd lipc-get-prop lipc-set-prop lipc-wait-event mkfifo; do
    command -v "$tool" >/dev/null || { log "Missing: $tool"; exit 1; }
done
[ -x "$FBINK" ] || { log "FBInk missing"; exit 1; }
ORIGINAL_WIFI=$(lipc-get-prop com.lab126.cmd wirelessEnable)
case "$ORIGINAL_WIFI" in
    0|1) ;;
    *) log "Unknown initial Wi-Fi state" ;;
esac

if lipc-set-prop -s com.lab126.blanket unload screensaver
then
    SAVER_DISABLED=1
else
    log "Cannot disable screensaver"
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

    log "$EVENT"

    case "$EVENT" in

        goingToScreenSaver*)
            hide_weather_chrome
            sleep 2
            show_cached || log "No image to redraw"
            ;;

        readyToSuspend*)
            DELAY=$(next_delay)
            if lipc-set-prop -i com.lab126.powerd rtcWakeup "$DELAY"; then
                log "Wake requested in $DELAY seconds"
            else
                log "Wake request FAILED"
            fi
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

log "Event stream closed"
exit 1
