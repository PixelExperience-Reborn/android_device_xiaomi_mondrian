#!/system/bin/sh
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience mondrian: the SELinux denials of the device, for the policy
# (sepolicy/ of the device trees and the Qualcomm policy). Run as root:
#   su -c "sh pe_avc_diag.sh"
# It only reads the state and takes a few seconds. Best run a few minutes after
# a boot in which the features to check were used (camera, calls, Wi-Fi,
# Bluetooth, fingerprint, NFC, charging, Dolby, screen modes).
#
# Each run writes a new report, never overwriting an earlier one:
#   /sdcard/Download/pe_avc_diag/pe_avc_diag_<date>_<time>.txt
#
# Sources: the kernel log and all the logcat buffers of this boot, the logcat of
# this boot that rootdir/etc/init/debug/pe_bootlog.rc keeps on /metadata from
# the start (userdebug and eng), and, in a section of its own, the kernel log of
# the previous boot (pstore, kept by the same rc).
#
# Personal data stays out of the report: a denial keeps the SELinux types, the
# class, the permissions, and the object only when it is a system object (a
# service, a HAL interface, a property, a device or system file). The process
# name of an app is never written, nor the file names of app or user data,
# nor names that look like an app package; e-mail addresses, phone numbers,
# MAC addresses and long numbers are masked in the whole report.

DIR=/sdcard/Download/pe_avc_diag
BOOTLOG=/metadata/pe_bootlog

if [ "$(id -u)" != 0 ]; then
    echo "Run as root: su -c \"sh $0\""
    exit 1
fi

mkdir -p "$DIR" || exit 1
STAMP=$(date +%Y%m%d_%H%M%S)
OUT="$DIR/pe_avc_diag_$STAMP.txt"
n=1
while [ -e "$OUT" ]; do OUT="$DIR/pe_avc_diag_${STAMP}_$n.txt"; n=$((n + 1)); done
TMP=/data/local/tmp/pe_avc_diag.$$
mkdir -p "$TMP" || exit 1
trap 'rm -rf "$TMP"' EXIT INT TERM

section() { echo; echo "===== $* ====="; }

# E-mail addresses, phone numbers, MAC addresses, long numbers.
mask() {
    sed -E \
        -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' \
        -e 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/<mac>/g' \
        -e 's/\+[0-9]{1,3}[ .-]?\(?[0-9]{1,4}\)?([ .-]?[0-9]{2,4}){2,4}/<phone>/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g'
}

# The denials on stdin (raw log lines) as one record per line, tab separated:
#   permissions, source type, target type, class, object, device, process, permissive
# Contexts are reduced to their type. The object is the property, the HAL
# interface or the service for those classes, else the path or the name, plus
# the ioctl command. The process (comm) is left out for app domains, and the
# object for app and user data and for names that look like an app package.
avc_records() {
    awk '
    function field(key,   v) {
        if (match($0, " " key "=\"[^\"]*\"")) return substr($0, RSTART + length(key) + 3, RLENGTH - length(key) - 4)
        if (match($0, " " key "=[^ ]+")) return substr($0, RSTART + length(key) + 2, RLENGTH - length(key) - 2)
        return ""
    }
    function ctype(c,   n, a) { n = split(c, a, ":"); return n >= 3 ? a[3] : c }
    /avc: *denied/ {
        if (!match($0, /\{[^}]*\}/)) next
        perms = substr($0, RSTART + 1, RLENGTH - 2); gsub(/^ +| +$/, "", perms); gsub(/  +/, " ", perms)
        s = ctype(field("scontext")); t = ctype(field("tcontext")); c = field("tclass")
        if (s == "" || t == "" || c == "") next
        obj = ""
        if ((v = field("property")) != "") obj = "property=" v
        else if ((v = field("interface")) != "") obj = "interface=" v
        else if (c == "service_manager" && (v = field("name")) != "") obj = "service=" v
        else if ((v = field("path")) != "") obj = "path=" v
        else if ((v = field("name")) != "") obj = "name=" v
        sysobj = (obj ~ /^(property|interface|service)=/)
        app = (s ~ /(^|_)app(_|$)|^isolated|^untrusted|^ephemeral|^sdk_sandbox|^webview|^app_zygote/)
        userdata = (t ~ /(^|_)app_data_file$|^privapp_data_file$|^app_exec_data_file$|^apk_|^asec_|^dalvikcache_data_file$|^media_rw_data_file$|^mediaprovider_data_file$|^fuse$|^sdcardfs$|^vfat$|^exfat$|^storage_file$|^mnt_user_file$|^mnt_media_rw_file$|^app_fuse_file$|^ringtone_file$|^shell_data_file$|^radio_data_file$|^bluetooth_data_file$|^nfc_data_file$|^system_app_data_file$|^textclassifier_data_file$|^user_profile_|^rollback_data_file$/)
        private = (obj ~ /^(path|name)=/ && \
                   (obj ~ /^path=\/(data\/(data|user|user_de|media|app|misc_ce|misc_de|system_ce|system_de|vendor_ce|vendor_de)|storage|sdcard|mnt\/(user|media_rw|pass_through|expand))/ || \
                    (obj ~ /[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z]/ && obj !~ /^(path|name)=(\/[^ ]*\/)?(vendor|android|com\.android|com\.qualcomm|com\.qti|org\.codeaurora|lib|ld-|qcom|xiaomi|mi_|pe_|apex|init|ueventd|hw|sys|ro|persist)/)))
        if (!sysobj && (userdata || private || (app && obj ~ /^(path|name)=/ && obj ~ /[A-Za-z]{3,}\.[A-Za-z]{3,}\./))) obj = "<user data>"
        if ((v = field("ioctlcmd")) != "") obj = obj (obj == "" ? "" : " ") "ioctlcmd=" v
        comm = app ? "<app>" : field("comm")
        print perms "\t" s "\t" t "\t" c "\t" obj "\t" field("dev") "\t" comm "\t" field("permissive")
    }'
}

# The unique records (avc_records) with their count, the most frequent first.
unique_records() {
    sort | uniq -c | sort -rn | sed -E 's/^ *([0-9]+) /\1\t/'
}

# allow rules from the records: one line per source, target and class with all
# their permissions; "# blocked" marks those denied while enforcing.
allow_rules() {
    awk -F '\t' '
    {
        k = $2 " " $3 ":" $4
        n = split($1, p, " ")
        for (i = 1; i <= n; i++) if (!((k, p[i]) in seen)) { seen[k, p[i]] = 1; perms[k] = perms[k] " " p[i] }
        if ($8 == "0") blocked[k] = 1
        keys[k] = 1
    }
    END {
        for (k in keys) {
            split(k, a, " ")
            printf "allow %s { %s };%s\n", k, substr(perms[k], 2), (k in blocked) ? "   # blocked" : ""
        }
    }' | sort
}

# Lines of init and of the service managers about failing services, properties
# and contexts. The command line of an app that sent a control message is left
# out.
init_problems() {
    grep -E 'init: .*(Could not|Unable to|[Ff]ailed|Invalid|denied|setexeccon|No such|not found|Untrusted|exited with status|received signal|restarting|critical|SELinux)|SELinux: .*(Could not|not valid|[Ii]nvalid|unknown|[Ff]ailed|No match|[Ee]rror)|selinux_android|(servicemanager|hwservicemanager|ServiceManagerCppClient|vintf).*(not found|Could not|[Ff]ailed|didn.t|declared|Waiting)|avc: *received|audit: .*(rate limit|backlog limit|lost)' |
        sed -E -e 's/(from pid: [0-9]+ \()[^\/)][^)]*\)/\1<app>)/g' \
               -e 's/((seinfo|name|pkgname|packageName|package|process)[=: ]+)[A-Za-z0-9_.:]+/\1<app>/g'
}

{
    section "PixelExperience mondrian: SELinux denials, $STAMP"
    echo "build: $(getprop ro.build.fingerprint)"
    echo "vendor: $(getprop ro.vendor.build.fingerprint)"
    echo "kernel: $(uname -r)"
    echo "uptime: $(cut -d ' ' -f 1 /proc/uptime) s"
    echo "SELinux now: $(getenforce 2>/dev/null)"
    echo "boot config: $(grep -o 'androidboot.selinux = "[a-z]*"' /proc/bootconfig 2>/dev/null)"
    echo "policy: $(sha256sum /sys/fs/selinux/policy 2>/dev/null | cut -c1-16) (loaded), $(ls /vendor/etc/selinux/precompiled_sepolicy /odm/etc/selinux/precompiled_sepolicy 2>/dev/null | tr '\n' ' ')"
    echo "pe_bootlog: $(ls "$BOOTLOG" 2>/dev/null | tr '\n' ' ')"

    { dmesg 2>/dev/null; logcat -d -b all 2>/dev/null; cat "$BOOTLOG"/logcat.txt* 2>/dev/null; } > "$TMP/boot.log"
    grep -a 'avc: *denied' "$TMP/boot.log" | avc_records > "$TMP/records.tsv"
    echo "denials of this boot: $(wc -l < "$TMP/records.tsv") lines, $(sort -u "$TMP/records.tsv" | wc -l) unique, $(grep -c '	0$' "$TMP/records.tsv") blocked (permissive=0)"
    echo "audit messages lost (rate limit / backlog): $(grep -a -c -E 'audit: .*(rate limit|backlog limit|lost)' "$TMP/boot.log")"

    section "denials of this boot, unique (count, permissions, source, target, class, object, device, process, permissive)"
    unique_records < "$TMP/records.tsv" | head -n 1500

    section "as allow rules (to check against the policy, not to copy blindly)"
    allow_rules < "$TMP/records.tsv"

    section "init, SELinux and service manager problems of this boot (unique)"
    init_problems < "$TMP/boot.log" | sed -E -e 's/^[0-9-]+ [0-9:.]+ +[0-9]+ +[0-9]+ [A-Z] //' -e 's/^(<[0-9]+>)?\[ *[0-9.]+\] //' -e 's/pid[=: ]+[0-9]+/pid=N/g' | sort | uniq -c | sort -rn | head -n 600

    section "native crashes of this boot (count, binary)"
    logcat -d -b crash 2>/dev/null | grep -o '>>> /[^ ]* <<<' | sed -E 's/>>> | <<<//g' | sort | uniq -c | sort -rn

    section "denials of the previous boot (kernel log from pstore; may be an earlier build)"
    if [ -r "$BOOTLOG/last_kmsg.txt" ]; then
        grep -a 'avc: *denied' "$BOOTLOG/last_kmsg.txt" | avc_records | unique_records | head -n 400
    else
        echo "(none: $BOOTLOG/last_kmsg.txt is missing)"
    fi

    section "done"
} 2>&1 | mask > "$OUT"

echo "Report: $OUT"
