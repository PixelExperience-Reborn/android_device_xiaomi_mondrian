#!/system/bin/sh
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience mondrian: what a reboot keeps, and what the phone reports right
# after it. For three reports on the build with the policies (enforcing):
#   - after a reboot the dark theme is off again and Wi-Fi is on again, although
#     the dark theme was on and Wi-Fi off before it;
#   - the notification shade does not look right with the dark theme;
#   - after a boot the battery icon is gray and empty, without the percentage,
#     until a charger is connected.
#
# Run as root, the same command twice:
#   su -c "sh /sdcard/Download/pe_boot_diag.sh"
#   1. dark theme on, Wi-Fi off, wait a minute, run it: it notes the state;
#   2. reboot, do not connect a charger, unlock, run it again.
# Every run writes a report; from the second one on, the report compares the
# state with the note of the boot before.
#
# Writes: the report; the note, in /metadata/pe_bootlog (a reboot never rolls
# /metadata back, unlike /data during a userdata checkpoint); and two probes,
# renewed on every run, that tell what a reboot keeps: the setting
# global/pe_boot_diag_probe (SettingsProvider, like the dark theme and Wi-Fi)
# and the file /data/local/tmp/pe_boot_diag_probe (plain /data). "--clean"
# removes the note and both probes.
#
#   /sdcard/Download/pe_boot_diag/pe_boot_diag_<date>_<time>.txt
#
# Personal data stays out of the report: quoted text in logs (network names) is
# masked, and so are app package names, MAC addresses, e-mail addresses, phone
# numbers, long numbers and long hex strings. The rules of "Rules" are counted,
# never printed (they can hold network names and Bluetooth addresses).

DIR=/sdcard/Download/pe_boot_diag
BOOTLOG=/metadata/pe_bootlog
NOTE=$BOOTLOG/pe_boot_diag_note.txt
PROBE_KEY=pe_boot_diag_probe
PROBE_FILE=/data/local/tmp/pe_boot_diag_probe
SUI=com.android.systemui/.SystemUIService

if [ "$(id -u)" != 0 ]; then
    echo "Run as root: su -c \"sh $0\""
    exit 1
fi

if [ "$1" = "--clean" ]; then
    rm -f "$NOTE" "$PROBE_FILE"
    settings delete global "$PROBE_KEY" >/dev/null 2>&1
    echo "Removed the note and the probes."
    exit 0
fi

mkdir -p "$DIR" || exit 1
[ -d "$BOOTLOG" ] || mkdir -p "$BOOTLOG" 2>/dev/null
[ -d "$BOOTLOG" ] && [ -w "$BOOTLOG" ] || NOTE=$DIR/pe_boot_diag_note.txt
STAMP=$(date +%Y%m%d_%H%M%S)
OUT="$DIR/pe_boot_diag_$STAMP.txt"
n=1
while [ -e "$OUT" ]; do OUT="$DIR/pe_boot_diag_${STAMP}_$n.txt"; n=$((n + 1)); done
TMP=/data/local/tmp/pe_boot_diag.$$
mkdir -p "$TMP" || exit 1
trap 'rm -rf "$TMP"' EXIT INT TERM

BOOT_ID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)
NOW=$(date +%s)
UP=$(cut -d . -f 1 /proc/uptime)
BOOTED_AT=$((NOW - UP))

# The settings that a reboot is expected to keep, as namespace:key.
KEYS="global:wifi_on global:wifi_wakeup_enabled global:wifi_scan_always_enabled
global:airplane_mode_on global:satellite_mode_enabled global:bluetooth_on
secure:ui_night_mode secure:ui_night_mode_custom_type
secure:ui_night_mode_override_on secure:ui_night_mode_override_off
secure:ui_night_mode_last_computed secure:dark_theme_custom_start_time
secure:dark_theme_custom_end_time secure:pure_black_theme_enabled
secure:user_setup_complete system:screen_brightness system:screen_off_timeout
global:$PROBE_KEY"

section() { echo; echo "===== $* ====="; }

# Kernel and log lines without the Wi-Fi driver and supplicant ones (they carry
# network names).
no_wlan() { grep -a -v -iE 'wifi|wpa|supplicant|ssid|bssid|hostapd|cnss|wlan'; }

# Quoted text, e-mail addresses, MAC addresses, phone numbers, long hex strings,
# long numbers, then app package names (a dotted name of three or more parts
# that is not one of the platform's own).
mask() {
    sed -E \
        -e 's/"[^"]*"/"<q>"/g' \
        -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' \
        -e 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/<mac>/g' \
        -e 's/\+[0-9]{1,3}[ .-]?\(?[0-9]{1,4}\)?([ .-]?[0-9]{2,4}){2,4}/<phone>/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9a-fA-F]{16,}([^0-9A-Za-z]|$)/\1<hex>\2/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g' |
    awk '
    {
        s = $0; out = ""
        while (match(s, /[A-Za-z][A-Za-z0-9_]*\.[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+/)) {
            m = substr(s, RSTART, RLENGTH)
            if (m !~ /^(android|com\.android|com\.google\.android|com\.qualcomm|com\.qti|vendor|org\.codeaurora|org\.pixelexperience|persist|ro|sys|init|ctl|java|javax|kotlin|kotlinx|dalvik|libcore|androidx|debug|log|dev|net|wifi|bluetooth|vold|hw|apex)\./ && m !~ /\.(xml|txt|rc|so|apk|jar|bin|conf|json|cfg|prop)$/)
                m = "<app>"
            out = out substr(s, 1, RSTART - 1) m
            s = substr(s, RSTART + RLENGTH)
        }
        print out s
    }'
}

# key=value lines of the state that a reboot should keep, plus the mount options
# of /data and /metadata and the settings files, for the note and the report.
state() {
    echo "boot_id=$BOOT_ID"
    echo "time=$NOW"
    echo "booted_at=$BOOTED_AT"
    for k in $KEYS; do
        echo "$k=$(settings get "${k%%:*}" "${k#*:}" 2>/dev/null)"
    done
    echo "probe_file=$(cat "$PROBE_FILE" 2>/dev/null)"
    echo "checkpoint_committed=$(getprop vold.checkpoint_committed)"
    grep -E ' /data | /metadata ' /proc/mounts | awk '{ print "mount_" $2 "=" $3 " " $4 }'
    ls -lZ /data/system/users/0 2>/dev/null | awk '/settings_/ { print "file_" $NF "=" $0 }'
}

# The probes for the next boot: the setting is written by SettingsProvider (it
# writes its file within 2 s), the file by the shell with a sync.
renew_probes() {
    settings put global "$PROBE_KEY" "$NOW" >/dev/null 2>&1
    echo "$NOW" > "$PROBE_FILE" 2>/dev/null
    sleep 3
    sync
}

# The log of this boot from the start (pe_bootlog, userdebug) and the logcat and
# kernel log in memory, each line once.
{ cat "$BOOTLOG"/logcat.txt* 2>/dev/null; logcat -d -b all -v threadtime 2>/dev/null; dmesg 2>/dev/null; } |
    awk '!seen[$0]++' > "$TMP/boot.log"

state > "$TMP/now.txt"
NOTE_ID=$(sed -n 's/^boot_id=//p' "$NOTE" 2>/dev/null)

{
    section "PixelExperience mondrian: state after a reboot, $STAMP"
    echo "build: $(getprop ro.build.id) $(getprop ro.build.version.incremental) $(getprop ro.build.type) $(getprop ro.build.tags), security patch $(getprop ro.build.version.security_patch)"
    echo "kernel: $(uname -r)"
    echo "SELinux: $(getenforce 2>/dev/null)"
    echo "uptime: $UP s, booted at $(date -d @$BOOTED_AT '+%F %T' 2>/dev/null || echo $BOOTED_AT)"
    echo "slot: $(getprop ro.boot.slot_suffix), verified boot: $(getprop ro.boot.verifiedbootstate), boot completed: $(getprop sys.boot_completed)"
    echo "boot reason: $(getprop ro.boot.bootreason) / $(getprop sys.boot.reason) / last: $(getprop sys.boot.reason.last)"
    echo "boot reason history: $(getprop persist.sys.boot.reason.history | tr '\n' ' ')"
    echo "note: $NOTE ($( [ -n "$NOTE_ID" ] && { [ "$NOTE_ID" = "$BOOT_ID" ] && echo "this boot" || echo "boot before"; } || echo "none"))"

    section "what the reboot kept (note of the boot before -> now)"
    if [ -n "$NOTE_ID" ] && [ "$NOTE_ID" != "$BOOT_ID" ]; then
        awk -F '=' '
            NR == FNR { k = $1; sub(/^[^=]*=/, ""); before[k] = $0; next }
            { k = $1; sub(/^[^=]*=/, ""); now[k] = $0; keys[++n] = k }
            END {
                for (i = 1; i <= n; i++) {
                    k = keys[i]
                    if (k == "boot_id" || k == "time" || k == "booted_at") continue
                    mark = (before[k] == now[k]) ? "same   " : "CHANGED"
                    printf "%s %s\n    before: %s\n    now:    %s\n", mark, k, before[k], now[k]
                }
                for (k in before) if (!(k in now)) printf "GONE    %s\n    before: %s\n", k, before[k]
            }' "$NOTE" "$TMP/now.txt"
        nb=$(sed -n 's/^time=//p' "$NOTE")
        echo
        echo "noted at $(date -d @$nb '+%F %T' 2>/dev/null || echo $nb), this boot started $((BOOTED_AT - nb)) s later"
        echo "probe setting: noted $(sed -n "s/^global:$PROBE_KEY=//p" "$NOTE"), now $(settings get global "$PROBE_KEY" 2>/dev/null)"
        echo "probe file:    noted $(sed -n 's/^probe_file=//p' "$NOTE"), now $(cat "$PROBE_FILE" 2>/dev/null)"
        echo "(the probes are written at every run: a probe of the run before the reboot that is"
        echo " missing now was lost by the reboot)"
    else
        echo "(no note of an earlier boot: this is the first run, or the note was taken in this boot)"
        echo
        cat "$TMP/now.txt"
    fi

    section "userdata checkpoint and slot (what decides if /data keeps the writes of a boot)"
    grep -E ' /data | /metadata ' /proc/mounts
    echo "vold.checkpoint_committed=$(getprop vold.checkpoint_committed)"
    getprop | grep -iE 'checkpoint|update_verifier|ota\.warm_reset|boot\.slot|bootctl|boot_control' | head -n 20
    echo "metadata/vold/checkpoint: $(cat /metadata/vold/checkpoint 2>/dev/null || echo none)"
    for c in supportsCheckpoint isCheckpointing needsRollback; do
        echo "vdc checkpoint $c: $(timeout 10 vdc checkpoint $c 2>&1 | tail -n 1)"
    done
    slot=$(timeout 10 bootctl get-current-slot 2>/dev/null)
    echo "bootctl current slot: $slot"
    for s in 0 1; do
        r=$(timeout 10 bootctl is-slot-marked-successful $s 2>&1); rc=$?
        echo "bootctl slot $s marked successful: exit $rc ${r}"
    done

    section "SettingsProvider files (time now $(date '+%F %T'))"
    ls -lZ /data/system/users/0 2>/dev/null | grep settings_
    ls -lZd /data/system/users/0 /data/system 2>/dev/null

    section "previous shutdown (kernel log of the boot before, pstore)"
    if [ -r "$BOOTLOG/last_kmsg.txt" ]; then
        grep -a -iE 'reboot|restarting|power down|shutdown|panic|watchdog|oops|sysrq|f2fs|checkpoint|unmount|emergency' "$BOOTLOG/last_kmsg.txt" | no_wlan | tail -n 40
        echo "--- last lines"
        no_wlan < "$BOOTLOG/last_kmsg.txt" | tail -n 15
    else
        echo "(none: $BOOTLOG/last_kmsg.txt is missing)"
    fi

    section "logs of the boot (pe_bootlog keeps the start of the boots before too): settings, dark theme, Wi-Fi state, checkpoint, crashes"
    # Wi-Fi tags only for the lines about the Wi-Fi state, never the scan
    # results or the networks.
    grep -a -E ' [VDIWEF] (SettingsState|SettingsProvider|UiModeManager[A-Za-z]*|WifiService[A-Za-z]*|WifiSettingsStore|WakeupController|ActiveModeWarden|vold|Checkpoint|update_verifier|BootControl|android\.hardware\.boot[^ :]*|bootctl|RescueParty|PackageWatchdog|CrashRecovery[A-Za-z]*|StorageManagerService|ThemeOverlayController|AutomationRulesEngine|AndroidRuntime) *:' "$TMP/boot.log" |
        awk '
            / (WifiService[A-Za-z]*|WifiSettingsStore|WakeupController|ActiveModeWarden) *:/ {
                if ($0 ~ /setWifiEnabled|persistWifiState|handleWifiToggled|WIFI_ON|wifi_on|[Tt]oggle|[Aa]irplane|[Ss]atellite|WakeupController.*(start|stop|[Aa]ctive|[Ww]ak|[Ee]nabl)/ && $0 !~ /[Ss][Ss][Ii][Dd]|[Ss]can[Rr]esult|networks/) print
                next
            }
            / AndroidRuntime *:/ { if ($0 ~ /FATAL|Process:|SYSTEM PROCESS/) print; next }
            { print }' | grep -v -iE 'ssid|supplicant|hostapd|cnss|wlan' | tail -n 600
    echo "--- kernel"
    grep -a -iE 'f2fs|checkpoint' "$TMP/boot.log" | grep -v ' [VDIWEF] ' | no_wlan | tail -n 40

    section "battery (now)"
    timeout 20 dumpsys battery 2>&1
    echo "--- power supplies: name, label, type, present, status, capacity, online, scope"
    for d in /sys/class/power_supply/*; do
        [ -e "$d" ] || continue
        real=$(readlink -f "$d")
        lab=$(ls -dZ "$real" 2>/dev/null | awk '{ print $1 }')
        line="${d##*/} $lab"
        for a in type present status capacity online scope; do
            if [ -e "$d/$a" ]; then
                v=$(cat "$d/$a" 2>&1 | head -n 1 | sed -E 's/^cat: [^:]*: //; s/ /_/g')
            else
                v=-
            fi
            line="$line $a=$v"
        done
        echo "$line"
    done
    echo "--- labels of the battery files"
    ls -lZ /sys/class/power_supply/battery/ 2>/dev/null | grep -E ' (present|capacity|status|type|online)$'

    section "battery: health HAL, BatteryService and batterysecret logs of this boot"
    grep -a -E 'android\.hardware\.health-service\.qti|healthd|BatteryService|batterysecret|charger hold|batt_psy|battery/capacity|usb power supply' "$TMP/boot.log" |
        sed -E 's/[0-9a-fA-F]{8,}/<hex>/g' | tail -n 200

    section "battery: what SystemUI got (BatteryController, BatteryTableLog)"
    timeout 20 dumpsys activity service "$SUI" BatteryController 2>&1 | head -n 80
    echo "---"
    timeout 20 dumpsys activity service "$SUI" BatteryTableLog 2>&1 | head -n 150

    section "dark theme and colors (now)"
    echo "cmd uimode night: $(timeout 10 cmd uimode night 2>&1)"
    timeout 20 dumpsys uimode 2>&1 | grep -v -iE 'twilight|sunrise|sunset|location|latitude|longitude' | head -n 60
    echo "--- ThemeOverlayController"
    timeout 20 dumpsys activity service "$SUI" ThemeOverlayController 2>&1 | head -n 80
    echo "--- theme_customization_overlay_packages"
    settings get secure theme_customization_overlay_packages 2>/dev/null | tr -d '"'
    echo "--- theme overlays"
    timeout 20 cmd overlay list --user 0 2>/dev/null | grep -iE 'systemui:(accent|neutral|dynamic)|android\.theme|monet|theme' | head -n 40

    section "Rules (counted, never printed)"
    rules=$(settings get secure automation_rules 2>/dev/null)
    echo "rules: $(printf '%s' "$rules" | grep -o '"id"' | wc -l), with a dark theme action: $(printf '%s' "$rules" | grep -o '"dark_theme"' | wc -l)"

    section "SELinux denials of this boot for these parts (count, source, target, class, permissions)"
    grep -a 'avc: *denied' "$TMP/boot.log" |
        grep -E 'scontext=u:r:(hal_health[a-z_]*|batterysecret|charger[a-z_]*|system_server|vold|hal_bootctl[a-z_]*|update_verifier|platform_app|system_app|hal_wifi[a-z_]*|wificond|init|vendor_init):' |
        awk '{
            p = ""; if (match($0, /\{[^}]*\}/)) p = substr($0, RSTART, RLENGTH)
            s = $0; sub(/.*scontext=u:r:/, "", s); sub(/:.*/, "", s)
            t = $0; sub(/.*tcontext=u:object_r:/, "", t); sub(/:.*/, "", t)
            c = $0; sub(/.*tclass=/, "", c); sub(/ .*/, "", c)
            nm = ""; if (match($0, / name="[^"]*"/)) nm = substr($0, RSTART + 7, RLENGTH - 8)
            if (t ~ /app_data|media_rw|storage|fuse|sdcard|shell_data|user_profile/) nm = ""
            print s " " t " " c " " p " " nm
        }' | sort | uniq -c | sort -rn | head -n 120

    section "done"
} 2>&1 | mask > "$OUT"

# The note and the probes for the next boot, after the report has read the old ones.
renew_probes
state > "$NOTE" 2>/dev/null

echo "Report: $OUT"
if [ -n "$NOTE_ID" ] && [ "$NOTE_ID" != "$BOOT_ID" ]; then
    echo "It compares this boot with the boot before. Send this file."
else
    echo "State noted. Now reboot (no charger), unlock, and run the same command again."
fi
