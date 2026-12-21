#!/system/bin/sh
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience mondrian: diagnostics of the Google services (Play Store,
# Google app, Photos, Chrome blocked as "device not certified"). Run as root.
# It only reads the state, except for three harmless actions: it opens the
# Play Store once (to reproduce the block), asks Google Play services for a
# check-in, and creates and deletes one temporary attested key in the
# keystore (the hardware key attestation check, tools/gmsdiag/PeGmsAttest.smali).
# E-mail addresses, long numbers (IMEI, GSF ID, account ids) and phone
# numbers are masked; the GSF ID shows its last 4 digits only.
#
# Output: /sdcard/Download/pe_gms_diag.txt

OUT=/sdcard/Download/pe_gms_diag.txt
TMP=/data/local/tmp/pe_gms_diag
GOOGLE="com.google.android.gms com.google.android.gsf com.android.vending \
com.google.android.googlequicksearchbox com.google.android.apps.photos \
com.android.chrome com.google.android.setupwizard com.google.android.partnersetup \
com.google.android.gms.policy_sidecar_aps com.android.systemui"

if [ "$(id -u)" != 0 ]; then
    echo "Run as root: su -c sh $0"
    exit 1
fi

mask() {
    sed -E \
        -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g' \
        -e 's/\+[0-9]{9,15}/<phone>/g' \
        -e 's/(android_id[^0-9a-f]{1,4})[0-9a-f]{12,16}/\1<id>/g'
}

section() { echo; echo "===== $* ====="; }

mkdir -p "$TMP"
rm -f "$OUT"

# The hardware key attestation check: classes.dex of PeGmsAttest.smali
# (smali assemble --api 30), in base64.
cat > "$TMP/attest.b64" <<'PE_ATTEST_DEX'
ZGV4CjA0MABSQ3gIIkraMsHiYjYEExy7AKuDbf7PE/GUEQAAcAAAAHhWNBIAAAAAAAAAAPQQAABp
AAAAcAAAACAAAAAUAgAAIAAAAJQCAAABAAAAFAQAACsAAAAcBAAAAQAAAHQFAAAADAAAlAUAAJQF
AACfBQAAqQUAALoFAADFBQAA3wUAAOcFAAD4BQAA/AUAAP8FAAACBgAABgYAAAoGAAAPBgAAHgYA
ACIGAABbBgAAjAYAAKMGAAC2BgAAywYAAN8GAADzBgAADgcAACIHAAA5BwAAVQcAAGoHAACDBwAA
pQcAANIHAADsBwAACwgAACYIAABMCAAAeQgAAJUIAACpCAAA0wgAAOYIAADvCAAA8ggAAPYIAAD7
CAAAAAkAAAUJAAAICQAADAkAACAJAAA1CQAASgkAAG0JAAChCQAAqQkAALEJAADCCQAA3QkAAPsJ
AAAXCgAAPQoAAGYKAABtCgAAcgoAAHgKAACQCgAAnQoAAKUKAAC1CgAAvgoAAM8KAADZCgAA4woA
APgKAAAECwAAEAsAACMLAAAwCwAASAsAAFMLAABcCwAAagsAAIMLAACICwAAlAsAAJ0LAAClCwAA
qwsAALELAAC3CwAAvAsAAMkLAADdCwAA7gsAAPcLAAALDAAAEwwAABkMAAAoDAAAQQwAAGkMAAB1
DAAAfQwAAIgMAACVDAAAnwwAAAgAAAANAAAADwAAABAAAAARAAAAEgAAABMAAAAUAAAAFQAAABYA
AAAXAAAAGAAAABkAAAAaAAAAGwAAABwAAAAdAAAAHgAAAB8AAAAgAAAAIQAAACIAAAAjAAAAJAAA
ACUAAAAoAAAALQAAAC4AAAAvAAAAMAAAADEAAAAyAAAADgAAAAIAAAAADQAACwAAAAIAAADIDAAA
CwAAAAIAAADYDAAACQAAAAMAAAAAAAAACwAAAAUAAAD4DAAADAAAAAcAAADoDAAACQAAAAgAAAAA
AAAACgAAAAgAAADQDAAADAAAAAgAAAAIDQAACwAAAAgAAADIDAAACwAAAAkAAAD4DAAACQAAAAsA
AAAAAAAADAAAAAwAAADADAAACQAAAA4AAAAAAAAADAAAAA8AAAAIDQAACwAAABEAAAD4DAAACwAA
ABIAAAD4DAAACQAAABMAAAAAAAAACQAAABYAAAAAAAAACQAAABgAAAAAAAAAKAAAABkAAAAAAAAA
KQAAABkAAAD4DAAAKgAAABkAAACwDAAAKwAAABkAAACoDAAALAAAABkAAADwDAAAKQAAABkAAAC4
DAAAKQAAABkAAADgDAAAKQAAABkAAADYDAAACQAAABsAAAAAAAAACwAAABsAAAD4DAAACwAAABsA
AADIDAAACwAAAB8AAAD4DAAACgAEAFgAAAABABgANQAAAAEACAA9AAAAAQAJAFEAAAABABsAVgAA
AAEAFQBYAAAAAQAXAF4AAAABAAkAZAAAAAIAFgAFAAAAAgADADwAAAACAAEAYQAAAAIAAABiAAAA
AgACAGMAAAAEABUAXAAAAAUABABDAAAABQAMAE0AAAAGAAcAZgAAAAgAHABFAAAACAAHAGUAAAAI
AAcAaAAAAAkAFAAFAAAACQAKADQAAAAJAAYAZwAAAAsACwBGAAAACwAGAGcAAAAMAAUAVAAAAA0A
HABIAAAADwANAEQAAAAPAA4ASwAAAA8AGgBSAAAAEQAVAEAAAAARAB8ARwAAABEADwBLAAAAEQAZ
AFUAAAASAB4AQQAAABIAEABLAAAAFAAcAEgAAAAUAB0ASgAAABQAEwBMAAAAFAARAE8AAAAUABMA
UAAAABYACQBCAAAAFwASAEkAAAAYAAYATgAAAAEAAAARAAAABwAAAAAAAAAmAAAAAAAAANIQAAAA
AAAACSAgY2F1c2U6IAAIIGlzc3Vlcj0ADyBwdWJrZXlfc2hhMjU2PQAJIHN1YmplY3Q9ABgxLjMu
Ni4xLjQuMS4xMTEyOS4yLjEuMTcABjxpbml0PgAPQW5kcm9pZEtleVN0b3JlAAJFQwABSQABTAAC
TEkAAkxMAANMTEwADUxQZUdtc0F0dGVzdDsAAkxaADdMYW5kcm9pZC9zZWN1cml0eS9rZXlzdG9y
ZS9LZXlHZW5QYXJhbWV0ZXJTcGVjJEJ1aWxkZXI7AC9MYW5kcm9pZC9zZWN1cml0eS9rZXlzdG9y
ZS9LZXlHZW5QYXJhbWV0ZXJTcGVjOwAVTGphdmEvaW8vUHJpbnRTdHJlYW07ABFMamF2YS9sYW5n
L0NsYXNzOwATTGphdmEvbGFuZy9JbnRlZ2VyOwASTGphdmEvbGFuZy9PYmplY3Q7ABJMamF2YS9s
YW5nL1N0cmluZzsAGUxqYXZhL2xhbmcvU3RyaW5nQnVpbGRlcjsAEkxqYXZhL2xhbmcvU3lzdGVt
OwAVTGphdmEvbGFuZy9UaHJvd2FibGU7ABpMamF2YS9sYW5nL3JlZmxlY3QvTWV0aG9kOwATTGph
dmEvc2VjdXJpdHkvS2V5OwAXTGphdmEvc2VjdXJpdHkvS2V5UGFpcjsAIExqYXZhL3NlY3VyaXR5
L0tleVBhaXJHZW5lcmF0b3I7ACtMamF2YS9zZWN1cml0eS9LZXlTdG9yZSRMb2FkU3RvcmVQYXJh
bWV0ZXI7ABhMamF2YS9zZWN1cml0eS9LZXlTdG9yZTsAHUxqYXZhL3NlY3VyaXR5L01lc3NhZ2VE
aWdlc3Q7ABlMamF2YS9zZWN1cml0eS9QdWJsaWNLZXk7ACRMamF2YS9zZWN1cml0eS9jZXJ0L1g1
MDlDZXJ0aWZpY2F0ZTsAK0xqYXZhL3NlY3VyaXR5L3NwZWMvQWxnb3JpdGhtUGFyYW1ldGVyU3Bl
YzsAGkxqYXZhL3V0aWwvQmFzZTY0JEVuY29kZXI7ABJMamF2YS91dGlsL0Jhc2U2NDsAKExqYXZh
eC9zZWN1cml0eS9hdXRoL3g1MDAvWDUwMFByaW5jaXBhbDsAEVBlR21zQXR0ZXN0LnNtYWxpAAdT
SEEtMjU2AAFWAAJWTAADVkxJAANWTEwAA1ZMWgABWgACW0IAEltMamF2YS9sYW5nL0NsYXNzOwAT
W0xqYXZhL2xhbmcvT2JqZWN0OwATW0xqYXZhL2xhbmcvU3RyaW5nOwAhW0xqYXZhL3NlY3VyaXR5
L2NlcnQvQ2VydGlmaWNhdGU7ADJhbmRyb2lkLnNlY3VyaXR5LmtleXN0b3JlMi5BbmRyb2lkS2V5
U3RvcmVQcm92aWRlcgAGYXBwZW5kAAZhdHRlc3QAD2F0dGVzdDogRkFJTEVEIAAZYXR0ZXN0OiBP
SywgY2hhaW5fbGVuZ3RoPQAcYXR0ZXN0OiBubyBjZXJ0aWZpY2F0ZSBjaGFpbgAaYXR0ZXN0X2Rl
dmljZV9pZHM6IEZBSUxFRCAAJGF0dGVzdF9kZXZpY2VfaWRzOiBPSywgY2hhaW5fbGVuZ3RoPQAn
YXR0ZXN0X2RldmljZV9pZHM6IG5vIGNlcnRpZmljYXRlIGNoYWluAAVidWlsZAADY2F0AARjZXJ0
ABZjZXJ0MCBhdHRlc3RhdGlvbl9leHQ9AAtkZWxldGVFbnRyeQAGZGlnZXN0AA5lbmNvZGVUb1N0
cmluZwAHZm9yTmFtZQAPZ2VuZXJhdGVLZXlQYWlyAAhnZXRCeXRlcwAIZ2V0Q2F1c2UAE2dldENl
cnRpZmljYXRlQ2hhaW4ACmdldEVuY29kZWQACmdldEVuY29kZXIAEWdldEV4dGVuc2lvblZhbHVl
AAtnZXRJbnN0YW5jZQAWZ2V0SXNzdWVyWDUwMFByaW5jaXBhbAAJZ2V0TWV0aG9kAAdnZXROYW1l
AAxnZXRQdWJsaWNLZXkAF2dldFN1YmplY3RYNTAwUHJpbmNpcGFsAANoZXgACmluaXRpYWxpemUA
B2luc3RhbGwABmludm9rZQAEbG9hZAAEbWFpbgAEbm9uZQADb3V0AAtwZS1nbXMtZGlhZwAScGVf
Z21zX2RpYWdfYXR0ZXN0AA9wZV9nbXNfZGlhZ19pZHMAB3ByaW50bG4AEnByb3ZpZGVyIGluc3Rh
bGw6IAAGcmVwb3J0AARyb290AA1yb290IGRlcl9iNjQ9ABdzZXRBdHRlc3RhdGlvbkNoYWxsZW5n
ZQAmc2V0RGV2aWNlUHJvcGVydGllc0F0dGVzdGF0aW9uSW5jbHVkZWQACnNldERpZ2VzdHMABnNo
YTI1NgAJc3Vic3RyaW5nAAt0b0hleFN0cmluZwAIdG9TdHJpbmcAB3ZhbHVlT2YAAgAAAAgACwAC
AAAACAAAAAEAAAAQAAAAAgAAAAgAHAABAAAAGwAAAAEAAAAAAAAAAQAAAB4AAAABAAAAFQAAAAIA
AAAHAB0AAgAAAAgAGgABAAAACAAAAAEAAAAaAAAAAgAAAAgACAAAAAAADgACAAMAAAAAAAAA7wAA
ACIAAgASQXAwBwDAARIRIxEeABICGgMnAE0DAQJuIAsAEAAaAVkAbhAQAAEADAFuIAkAEAA4DQUA
biAKANAAbhAIAAAADAAaAQcAGgIGAHEgGwAhAAwBbiAcAAEAbhAaAAEAcRAfAAIADAMSBG4gIABD
AG4gHgDDAAwEbiAdAMMAOQQMABoFOAA4DQQAGgU7AHEQBAAFAA4AIUVxEBIABQAMBhoHNwA4DQQA
Ggc6AHEgAQBnAAwGcRAEAAYAOA0DAA4AEgY1VowARgcEBh8HFAASC9gIBf8zhgYAEhsaCF8AKAtx
EBIABgAMCBoJPgBxIAEAiQAMCG4QJwAHAAwJbhAqAAkADAkaCgMAcSABAKgADApxIAEAmgAMCnEQ
BAAKAG4QJQAHAAwJbhAqAAkADAkaCgEAcSABAKgADApxIAEAmgAMCnEQBAAKAG4QJgAHAAwJchAZ
AAkADAlxEAYACQAMCRoKAgBxIAEAqAAMCnEgAQCaAAwKcRAEAAoAOQYVABoJBABuICQAlwAMCXEQ
AgAJAAwJGgo/AHEgAQCaAAwKcRAEAAoAOAsXAG4QIwAHAAwJcQApAAAADApuICgAmgAMCRoKYABx
IAEAmgAMCnEQBAAKANgGBgEpAHb/DgAAAAMAAgACAAAAAAAAABAAAAAiAAkAcBATAAAAbiAUABAA
biAUACAAbhAVAAAADAARAAYAAQACAAAAAAAAACgAAAA5BQUAGgBXABEAIgAJAHAQEwAAACFREgI1
EhcASAMFAtUz/wDWMwABcRAPAAMADAMSFG4gEQBDAAwDbiAUADAA2AICASjqbhAVAAAADAARAAYA
AQADAAMAAAAAADcAAAAaADMAcRANAAAADAAaAVMAEgIjIxwAbjAOABADDAESAyMkHQBuMBgAMQQo
Bw0AGgFdAHEgBQABABoAWgASAXEgAAAQACgHDQAaATYAcSAFAAEAGgBbABIRcSAAABAAKAcNABoB
OQBxIAUAAQAOAAAAAAAAABUAAQAcAAAABgAEACkAAAAGAAcAAwELFgELIwELMAAAAgABAAIAAAAA
AAAABgAAAGIAAABuIAwAEAAOAAQAAgACAAAAAAAAACAAAABuEBcAAwAMAHEgAQACAAwAcRAEAAAA
bhAWAAMADAM4AxAAbhAXAAMADAAaAQAAcSABAAEADABxEAQAAAAo7Q4AAgABAAIAAAAAAAAADwAA
ABoAJwBxECIAAAAMAG4gIQAQAAwAcRACAAAADAARAAAABwAACpQaAQqEHgEKtB4BCZQfAQq4IAEK
1CABCqQhAAANAAAAAAAAAAEAAAAAAAAAAQAAAGkAAABwAAAAAgAAACAAAAAUAgAAAwAAACAAAACU
AgAABAAAAAEAAAAUBAAABQAAACsAAAAcBAAABgAAAAEAAAB0BQAAAiAAAGkAAACUBQAAARAAAA0A
AACoDAAAAxAAAAEAAAAQDQAAASAAAAcAAAAUDQAAACAAAAEAAADSEAAAABAAAAEAAAD0EAAA
PE_ATTEST_DEX

{
section "time"
date; uptime; echo "build date utc: $(getprop ro.build.date.utc)"

section "build identity of every partition"
getprop | grep -E '^\[ro\.((product|system|system_ext|vendor|odm|vendor_dlkm|odm_dlkm|system_dlkm|bootimage)\.)?build\.(fingerprint|id|tags|type|version\.(release|release_or_codename|sdk|incremental|security_patch)|date\.utc|description|display\.id|flavor)\]'
getprop | grep -E '^\[ro\.product\.((product|system|system_ext|vendor|odm|vendor_dlkm|odm_dlkm|system_dlkm|bootimage)\.)?(brand|device|manufacturer|model|name|marketname)\]'
getprop | grep -E '^\[ro\.product\.(first_api_level|cpu\.abilist|mod_device|[a-z]+_for_attestation)\]|^\[ro\.(board|vendor)\.(first_)?api_level\]|^\[ro\.vndk\.version\]'
getprop | grep -E '^\[ro\.(vendor\.build\.security_patch|build\.version\.security_patch)\]'

section "boot state, security, SELinux"
getprop | grep -E '^\[ro\.boot\.(verifiedbootstate|vbmeta\.(device_state|avb_version|hash_alg|size)|flash\.locked|veritymode|selinux|warranty_bit|hwc|hwversion|product\.hardware\.sku|slot_suffix|dynamic_partitions)\]'
getprop | grep -E '^\[ro\.(secure|debuggable|adb\.secure|force_debuggable|crypto\.(state|type)|control_privapp_permissions|oem_unlock_supported)\]|^\[(sys|persist\.sys)\.oem_unlock_allowed\]'
echo "getenforce: $(getenforce)"
cat /proc/cmdline 2>/dev/null | tr ' ' '\n' | grep -E 'selinux|verifiedboot|androidboot\.(hwc|mode)' 
cat /proc/bootconfig 2>/dev/null | grep -E 'selinux|verifiedboot|androidboot\.hwc'

section "Google properties"
getprop | grep -E '^\[ro\.(com\.google\.[a-z.]+|opa\.[a-z_.]+|setupwizard\.[a-z_.]+|error\.receiver\.system\.apps|atrace\.core\.services)\]'
getprop | grep -E '^\[(ro|persist)\.pe\.' | head -40

section "root and modules (names only)"
for d in /data/adb/magisk /data/adb/ksu /data/adb/ap /data/adb/modules; do [ -e "$d" ] && echo "present: $d"; done
ls /data/adb/modules 2>/dev/null | sed 's/^/module: /'
for f in /system/bin/su /system/xbin/su /sbin/su /debug_ramdisk/su; do [ -e "$f" ] && echo "present: $f"; done
echo "su domain: $(cat /proc/self/attr/current 2>/dev/null)"

section "Google packages"
for p in $GOOGLE; do
    echo "--- $p"
    dumpsys package "$p" | grep -E '^ +(versionCode|versionName|codePath|resourcePath|apexModuleName|firstInstallTime|lastUpdateTime|installerPackageName|installInitiatingPackageName|pkgFlags|privateFlags|signatures|dataDir|targetSdk|minSdk|User 0:)' | head -24
done
section "APEX of GMS"
pm list packages --apex-only 2>/dev/null | grep -i google
ls -l /apex 2>/dev/null | grep -i google
ls -l /data/apex/active /data/apex/decompressed 2>/dev/null | grep -i google
section "disabled or hidden system packages (Google)"
pm list packages -d 2>/dev/null | grep -i -E 'google|vending|chrome'
pm list packages -u 2>/dev/null | grep -i -E 'google|vending|chrome' | sort > "$TMP/u"; pm list packages 2>/dev/null | sort > "$TMP/i"; comm -23 "$TMP/u" "$TMP/i" | sed 's/^/uninstalled-for-user: /'

section "data of GSF and GMS (age: survived the update or created again)"
for f in /data/data/com.google.android.gsf /data/data/com.google.android.gsf/databases/gservices.db \
         /data/data/com.google.android.gms /data/data/com.google.android.gms/shared_prefs/Checkin.xml \
         /data/data/com.google.android.gms/databases /data/data/com.android.vending \
         /data/system/packages.xml; do
    [ -e "$f" ] && stat -c '%n | modify %y | change %z | inode %i' "$f"
done
echo "GSF ID (last 4 digits only):"
content query --uri content://com.google.android.gsf.gservices --where "name='android_id'" 2>&1 | sed -E 's/value=[0-9]*([0-9]{4})/value=...\1/'
echo "Checkin.xml (number values only):"
grep -E '<long |<int ' /data/data/com.google.android.gms/shared_prefs/Checkin.xml 2>/dev/null | head -60
echo "packages.xml version records:"
(abx2xml /data/system/packages.xml - 2>/dev/null || cat /data/system/packages.xml) | grep -E '<version ' | head

section "permissions and privapp allowlists of GMS"
for p in com.google.android.gms com.google.android.gsf com.android.vending; do
    echo "--- $p: denied install/runtime permissions"
    dumpsys package "$p" | grep -E 'granted=false' | sed 's/^ */  /' | head -40
done
ls -l /product/etc/permissions /system_ext/etc/permissions /system/etc/permissions 2>/dev/null | grep -i -E 'google|gms|mtg|vending'
ls -l /product/etc/sysconfig /system_ext/etc/sysconfig 2>/dev/null | grep -i -E 'google|gms|mtg|apex'
logcat -d -b main,system -v brief 2>/dev/null | grep -i -E 'privapp|Privileged permission' | tail -40

section "KeyMint, keystore, TEE"
service list 2>/dev/null | grep -i -E 'keymint|keystore|gatekeeper|secureclock|sharedsecret|remotelyprovisioned|authorization|weaver|secretkeeper'
lshal 2>/dev/null | grep -i -E 'keymaster|gatekeeper|keymint|qseecom|qteeconnector'
ps -A -o USER,PID,NAME,LABEL 2>/dev/null | grep -i -E 'keymint|keystore|gatekeeper|qseecom|qtee|tee'
getprop | grep -i -E 'keymint|keymaster|keystore|gatekeeper|qseecom|\.tee|spu' | grep -v -E 'fingerprint|serial'
ls -lZ /dev/qseecom /dev/smcinvoke 2>/dev/null
dmesg 2>/dev/null | grep -i -E 'qseecom|smcinvoke|keymaster|keymint|spcom|qtee' | tail -40

section "hardware key attestation (temporary key, deleted afterwards)"
base64 -d "$TMP/attest.b64" > "$TMP/attest.dex" 2>/dev/null && chmod 0444 "$TMP/attest.dex"
CLASSPATH="$TMP/attest.dex" app_process /system/bin PeGmsAttest 2>&1 | \
    sed -E '/^root /!s/serialNumber=[0-9A-Fa-f]+/serialNumber=<masked>/g' | head -80

section "reproduce: open the Play Store, ask GMS for a check-in"
monkey -p com.android.vending -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
sleep 8
am broadcast -a android.server.checkin.CHECKIN -p com.google.android.gms >/dev/null 2>&1
sleep 15
dumpsys activity activities 2>/dev/null | grep -i -E 'gmscompliance|UncertifiedDevice|mResumedActivity|topResumedActivity' | head -10
input keyevent KEYCODE_HOME >/dev/null 2>&1

section "SELinux denials (unique)"
{ dmesg 2>/dev/null; logcat -d -b all 2>/dev/null; } | grep 'avc: *denied' | \
    sed -E 's/.*avc: *denied *\{([^}]*)\}.*comm="([^"]*)".*scontext=([^ ]+) tcontext=([^ ]+) tclass=([^ ]+).*/\3 -> \4 : \5 {\1} comm=\2/' | \
    sed -E 's/:c[0-9]+(,c[0-9]+)*//g' | sort | uniq -c | sort -rn | head -400

section "log: Google certification, check-in, integrity, keystore"
logcat -d -b main,system,crash,events -v threadtime 2>/dev/null | grep -i -E \
    'gmscompliance|uncertif|DeviceCertification|certif|CheckinTask|CheckinService|Checkin|droidguard|integrity|SafetyNet|attest|keystore2|keymint|keymaster|km_compat|secureclock|sharedsecret|gatekeeper|GmsCore|Gservices|Finsky|PackageManager.*(gms|gsf|vending)|apexd.*google|FATAL' \
    | grep -v -i -E 'PeGmsAttest.*cert[0-9]' | tail -n 2500

section "log: crashes"
logcat -d -b crash -v threadtime 2>/dev/null | tail -n 400

section "done"
echo "Collected: $(date)"
} 2>&1 | mask > "$OUT"

rm -rf "$TMP"
echo "DONE: $OUT"
