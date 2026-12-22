#!/system/bin/sh
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience mondrian: diagnostics of the Google services (Play Store,
# Google app, Photos, Chrome). Run as root, with the screen on and unlocked;
# it takes about four minutes.
#
# It only reads the state, except for these harmless actions: it opens and
# closes the Play Store, Photos, the Google app and Chrome (twice), asks Google
# Play services for a check-in, and creates two temporary attested keys in the
# keystore, which are always deleted (tools/gmsdiag/PeGmsAttest.smali).
#
# Each run writes a new report, never overwriting an earlier one:
#   /sdcard/Download/pe_gms_diag/pe_gms_diag_<date>_<time>.txt
# and appends one line of hashed identifiers to
#   /sdcard/Download/pe_gms_diag/history.txt
# so that runs before and after a firmware update can be compared.
#
# Personal data is masked: e-mail addresses and account names, authorization
# tokens, cookies, passwords and other secrets, phone numbers in the usual
# formats, IMEI and other long numbers, MAC addresses, serial numbers. The GSF
# ID and the check-in id are never written: only a salted SHA-256 of the full
# value (the same on every run, so it shows whether the id changed) and, for the
# GSF ID, its last four digits.

DIR=/sdcard/Download/pe_gms_diag
APPS="com.android.vending com.google.android.apps.photos com.google.android.googlequicksearchbox com.android.chrome"
PKGS="com.google.android.gms com.google.android.gsf com.android.vending \
com.google.android.googlequicksearchbox com.google.android.apps.photos com.android.chrome \
com.google.android.setupwizard com.google.android.partnersetup com.android.systemui"

if [ "$(id -u)" != 0 ]; then
    echo "Run as root: su -c \"sh $0\""
    exit 1
fi

mkdir -p "$DIR" || exit 1
STAMP=$(date +%Y%m%d_%H%M%S)
OUT="$DIR/pe_gms_diag_$STAMP.txt"
n=1
while [ -e "$OUT" ]; do OUT="$DIR/pe_gms_diag_${STAMP}_$n.txt"; n=$((n + 1)); done
HIST="$DIR/history.txt"
TMP=/data/local/tmp/pe_gms_diag.$$
mkdir -p "$TMP" || exit 1

# The hardware key attestation check: classes.dex of PeGmsAttest.smali
# (smali assemble --api 30), in base64.
cat > "$TMP/attest.b64" <<'PE_ATTEST_DEX'
ZGV4CjA0MAC5lvYYOQ0UZFNOorw3PXpABCJL3D8jZRr0EwAAcAAAAHhWNBIAAAAAAAAAAFQTAAB4
AAAAcAAAACAAAABQAgAAIwAAANACAAABAAAAdAQAAC8AAAB8BAAAAQAAAPQFAADgDQAAFAYAABQG
AAAfBgAAKQYAADoGAABFBgAAXwYAAGoGAAB7BgAAhQYAAI0GAACeBgAAogYAAMEGAADEBgAAxwYA
AMsGAADPBgAA1AYAAOMGAADnBgAAIAcAAFEHAABoBwAAewcAAJAHAACkBwAAuAcAANMHAADnBwAA
/gcAABoIAAAvCAAASAgAAGoIAACXCAAAsQgAANAIAADrCAAAEQkAAD4JAABaCQAAbgkAAJgJAACr
CQAAtAkAALcJAAC7CQAAwAkAAMUJAADLCQAA0AkAANMJAADXCQAA2wkAAO8JAAAECgAAGQoAADwK
AABACgAARwoAAHsKAACDCgAAiwoAAJwKAAC3CgAA1QoAAPEKAAAXCwAAQAsAAEgLAABPCwAAVAsA
AFoLAAByCwAAewsAAIcLAACRCwAAoAsAAK0LAAC1CwAAxQsAAM0LAADWCwAA5wsAAPELAAD7CwAA
EAwAABwMAAAoDAAAOwwAAEgMAABgDAAAawwAAHQMAACCDAAAmwwAAKAMAACsDAAAtQwAAL0MAADD
DAAAyQwAAM8MAADUDAAA4QwAAPUMAAAGDQAADw0AACMNAAArDQAAMQ0AAEANAABKDQAAYw0AAIsN
AACXDQAAnw0AAKoNAAC3DQAAwQ0AAAwAAAARAAAAEwAAABQAAAAVAAAAFgAAABcAAAAYAAAAGQAA
ABoAAAAbAAAAHAAAAB0AAAAeAAAAHwAAACAAAAAhAAAAIgAAACMAAAAkAAAAJQAAACYAAAAnAAAA
KAAAACkAAAAsAAAAMgAAADQAAAA1AAAANgAAADcAAAA4AAAAEgAAAAIAAAAsDgAADwAAAAIAAAD0
DQAADwAAAAIAAAAEDgAADQAAAAMAAAAAAAAADwAAAAUAAAAkDgAAEAAAAAcAAAAUDgAADQAAAAgA
AAAAAAAADgAAAAgAAAD8DQAAEAAAAAgAAABADgAADwAAAAgAAAD0DQAADwAAAAkAAAAkDgAADQAA
AAsAAAAAAAAAEAAAAAwAAADsDQAADQAAAA4AAAAAAAAAEAAAAA8AAABADgAADwAAABEAAAAkDgAA
DwAAABIAAAAkDgAADQAAABMAAAAAAAAADQAAABYAAAAAAAAADQAAABgAAAAAAAAALAAAABkAAAAA
AAAALQAAABkAAAAkDgAALgAAABkAAADUDQAALwAAABkAAADMDQAAMQAAABkAAAAcDgAALQAAABkA
AADkDQAAMAAAABkAAAA0DgAALQAAABkAAAAMDgAALQAAABkAAAAEDgAAMwAAABoAAADcDQAAMwAA
ABoAAAAkDgAADQAAABsAAAAAAAAADwAAABsAAAAkDgAADwAAABsAAAD0DQAADwAAAB8AAAAkDgAA
CgAEAGYAAAABABgAPQAAAAEACABGAAAAAQAVAEkAAAABABoASgAAAAEACQBfAAAAAQAcAGQAAAAB
ABUAZgAAAAEAFwBsAAAAAQAJAHMAAAACABYACAAAAAIAAwBFAAAAAgABAHAAAAACAAAAcQAAAAIA
AgByAAAABAAVAGoAAAAFAAQAUQAAAAUADABbAAAABgAHAHUAAAAIAB0AUAAAAAgAHwBTAAAACAAH
AHQAAAAIAAcAdwAAAAkAFAAIAAAACQAKADwAAAAJAAYAdgAAAAsACwBUAAAACwAGAHYAAAAMAAUA
YgAAAA0AHwBWAAAADwANAFIAAAAPAA4AWQAAAA8AGwBgAAAAEQAeAEwAAAARABUATQAAABEAIgBV
AAAAEQAPAFkAAAARABkAYwAAABIAIQBOAAAAEgAQAFkAAAAUAB8AVgAAABQAIABYAAAAFAATAFoA
AAAUABEAXQAAABQAEwBeAAAAFgAJAE8AAAAXABIAVwAAABgABgBcAAAAAQAAABEAAAAHAAAAAAAA
ACoAAAAAAAAAKhMAAAAAAAAJICBjYXVzZTogAAggaXNzdWVyPQAPIHB1YmtleV9zaGEyNTY9AAkg
c3ViamVjdD0AGDEuMy42LjEuNC4xLjExMTI5LjIuMS4xNwAJOiBGQUlMRUQgAA86IFNUSUxMIFBS
RVNFTlQACDogYWJzZW50AAY8aW5pdD4AD0FuZHJvaWRLZXlTdG9yZQACRUMAHUZBSUxFRCB0byBv
cGVuIHRoZSBrZXlzdG9yZTogAAFJAAFMAAJMSQACTEwAA0xMTAANTFBlR21zQXR0ZXN0OwACTFoA
N0xhbmRyb2lkL3NlY3VyaXR5L2tleXN0b3JlL0tleUdlblBhcmFtZXRlclNwZWMkQnVpbGRlcjsA
L0xhbmRyb2lkL3NlY3VyaXR5L2tleXN0b3JlL0tleUdlblBhcmFtZXRlclNwZWM7ABVMamF2YS9p
by9QcmludFN0cmVhbTsAEUxqYXZhL2xhbmcvQ2xhc3M7ABNMamF2YS9sYW5nL0ludGVnZXI7ABJM
amF2YS9sYW5nL09iamVjdDsAEkxqYXZhL2xhbmcvU3RyaW5nOwAZTGphdmEvbGFuZy9TdHJpbmdC
dWlsZGVyOwASTGphdmEvbGFuZy9TeXN0ZW07ABVMamF2YS9sYW5nL1Rocm93YWJsZTsAGkxqYXZh
L2xhbmcvcmVmbGVjdC9NZXRob2Q7ABNMamF2YS9zZWN1cml0eS9LZXk7ABdMamF2YS9zZWN1cml0
eS9LZXlQYWlyOwAgTGphdmEvc2VjdXJpdHkvS2V5UGFpckdlbmVyYXRvcjsAK0xqYXZhL3NlY3Vy
aXR5L0tleVN0b3JlJExvYWRTdG9yZVBhcmFtZXRlcjsAGExqYXZhL3NlY3VyaXR5L0tleVN0b3Jl
OwAdTGphdmEvc2VjdXJpdHkvTWVzc2FnZURpZ2VzdDsAGUxqYXZhL3NlY3VyaXR5L1B1YmxpY0tl
eTsAJExqYXZhL3NlY3VyaXR5L2NlcnQvWDUwOUNlcnRpZmljYXRlOwArTGphdmEvc2VjdXJpdHkv
c3BlYy9BbGdvcml0aG1QYXJhbWV0ZXJTcGVjOwAaTGphdmEvdXRpbC9CYXNlNjQkRW5jb2RlcjsA
EkxqYXZhL3V0aWwvQmFzZTY0OwAoTGphdmF4L3NlY3VyaXR5L2F1dGgveDUwMC9YNTAwUHJpbmNp
cGFsOwARUGVHbXNBdHRlc3Quc21hbGkAB1NIQS0yNTYAAVYAAlZMAANWTEkAA1ZMTAAEVkxMTAAD
VkxaAAFaAAJaTAACW0IAEltMamF2YS9sYW5nL0NsYXNzOwATW0xqYXZhL2xhbmcvT2JqZWN0OwAT
W0xqYXZhL2xhbmcvU3RyaW5nOwAhW0xqYXZhL3NlY3VyaXR5L2NlcnQvQ2VydGlmaWNhdGU7AAJd
IAAFYWZ0ZXIAMmFuZHJvaWQuc2VjdXJpdHkua2V5c3RvcmUyLkFuZHJvaWRLZXlTdG9yZVByb3Zp
ZGVyAAZhcHBlbmQABmF0dGVzdAAPYXR0ZXN0OiBGQUlMRUQgABlhdHRlc3Q6IE9LLCBjaGFpbl9s
ZW5ndGg9ABxhdHRlc3Q6IG5vIGNlcnRpZmljYXRlIGNoYWluABphdHRlc3RfZGV2aWNlX2lkczog
RkFJTEVEIAAkYXR0ZXN0X2RldmljZV9pZHM6IE9LLCBjaGFpbl9sZW5ndGg9ACdhdHRlc3RfZGV2
aWNlX2lkczogbm8gY2VydGlmaWNhdGUgY2hhaW4ABmJlZm9yZQAFYnVpbGQAA2NhdAAEY2VydAAW
Y2VydDAgYXR0ZXN0YXRpb25fZXh0PQAHY2xlYW51cAAKY2xlYW51cE9uZQAIY2xlYW51cFsADWNv
bnRhaW5zQWxpYXMAC2RlbGV0ZUVudHJ5AAZkaWdlc3QADmVuY29kZVRvU3RyaW5nAAZlcXVhbHMA
B2Zvck5hbWUAD2dlbmVyYXRlS2V5UGFpcgAIZ2V0Qnl0ZXMACGdldENhdXNlABNnZXRDZXJ0aWZp
Y2F0ZUNoYWluAApnZXRFbmNvZGVkAApnZXRFbmNvZGVyABFnZXRFeHRlbnNpb25WYWx1ZQALZ2V0
SW5zdGFuY2UAFmdldElzc3Vlclg1MDBQcmluY2lwYWwACWdldE1ldGhvZAAHZ2V0TmFtZQAMZ2V0
UHVibGljS2V5ABdnZXRTdWJqZWN0WDUwMFByaW5jaXBhbAADaGV4AAppbml0aWFsaXplAAdpbnN0
YWxsAAZpbnZva2UABGxvYWQABG1haW4ABG5vbmUAA291dAALcGUtZ21zLWRpYWcAEnBlX2dtc19k
aWFnX2F0dGVzdAAPcGVfZ21zX2RpYWdfaWRzAAdwcmludGxuABJwcm92aWRlciBpbnN0YWxsOiAA
BnJlcG9ydAAEcm9vdAANcm9vdCBkZXJfYjY0PQAIc2VwYXJhdGUAF3NldEF0dGVzdGF0aW9uQ2hh
bGxlbmdlACZzZXREZXZpY2VQcm9wZXJ0aWVzQXR0ZXN0YXRpb25JbmNsdWRlZAAKc2V0RGlnZXN0
cwAGc2hhMjU2AAlzdWJzdHJpbmcAC3RvSGV4U3RyaW5nAAh0b1N0cmluZwAHdmFsdWVPZgAAAAIA
AAAIAAsAAgAAAAgAAAABAAAABwAAAAEAAAAQAAAAAgAAAAgAHAABAAAAGwAAAAEAAAAAAAAAAQAA
AB4AAAABAAAAFQAAAAIAAAAHAB0AAgAAAAgAGgABAAAACAAAAAEAAAAaAAAAAwAAABEACAAIAAAA
AgAAAAgACAAAAAAADgACAAMAAAAAAAAA7AAAACIAAgASQXAwCQDAARIRIxEeABICGgMrAE0DAQJu
IA0AEAAaAWcAbhATAAEADAFuIAsAEAA4DQUAbiAMANAAbhAKAAAADAAaAQoAGgIJAHEgHgAhAAwB
biAfAAEAbhAdAAEAcRAjAAIADAMSBG4gJABDAG4gIgDDAAwEOQQMABoFQAA4DQQAGgVDAHEQBgAF
AA4AIUVxEBUABQAMBhoHPwA4DQQAGgdCAHEgAQBnAAwGcRAGAAYAOA0DAA4AEgY1VowARgcEBh8H
FAASC9gIBf8zhgYAEhsaCG0AKAtxEBUABgAMCBoJRwBxIAEAiQAMCG4QKwAHAAwJbhAuAAkADAka
CgMAcSABAKgADApxIAEAmgAMCnEQBgAKAG4QKQAHAAwJbhAuAAkADAkaCgEAcSABAKgADApxIAEA
mgAMCnEQBgAKAG4QKgAHAAwJchAcAAkADAlxEAgACQAMCRoKAgBxIAEAqAAMCnEgAQCaAAwKcRAG
AAoAOQYVABoJBABuICgAlwAMCXEQBAAJAAwJGgpIAHEgAQCaAAwKcRAGAAoAOAsXAG4QJwAHAAwJ
cQAtAAAADApuICwAmgAMCRoKbgBxIAEAmgAMCnEQBgAKANgGBgEpAHb/DgADAAIAAgAAAAAAAAAQ
AAAAIgAJAHAQFgAAAG4gFwAQAG4gFwAgAG4QGAAAAAwAEQAEAAEAAwABAAAAAAAsAAAAGgBLAHEg
AQAwAAwAGgE5AHEgAQAQAAwDGgAJAHEQIwAAAAwAEgFuICQAEAAaAWgAcTADABADGgFpAHEwAwAQ
Aw4ADQAaAQsAcSABABMADAFxIAcAAQAOAAwAAAAUAAEAAQELIQYAAwACAAEAAAAAAC4AAABuICAA
QwAKADgABQBuICEAQwBuICAAQwAKABoBBwA4AAQAGgEGAHEgAQBFAAwCcSABABIADAJxEAYAAgAO
AA0AcSABAEUADAEaAgUAcSABACEADAFxIAcAAQAOAAAAAAAeAAEAAQELHwYAAQACAAAAAAAAACgA
AAA5BQUAGgBlABEAIgAJAHAQFgAAACFREgI1EhcASAMFAtUz/wDWMwABcRARAAMADAMSFG4gFABD
AAwDbiAXADAA2AICASjqbhAYAAAADAARAAYAAQADAAMAAAAAAFUAAAAaADsAcRAPAAAADAAaAWEA
EgIjIxwAbjAQABADDAESAyMkHQBuMBsAMQQoBw0AGgFrAHEgBwABACFQOAATABIBRgAFARoBSQBu
IBIAAQAKATgBCAAaAG8AcRACAAAADgAaAEQAcRACAAAAGgBoABIBcSAAABAAKAcNABoBPgBxIAcA
AQAaAGkAEhFxIAAAEAAoBw0AGgFBAHEgBwABABoAOgBxEAIAAAAOAAAAAAAAABUAAQA1AAAABgAE
AEIAAAAGAAcAAwELFgELPAELSQAAAgABAAIAAAAAAAAABgAAAGIAAABuIA4AEAAOAAQAAgACAAAA
AAAAACAAAABuEBoAAwAMAHEgAQACAAwAcRAGAAAAbhAZAAMADAM4AxAAbhAaAAMADAAaAQAAcSAB
AAEADABxEAYAAAAo7Q4AAgABAAIAAAAAAAAADwAAABoAKwBxECYAAAAMAG4gJQAQAAwAcRAEAAAA
DAARAAAACQAACswcAQq0IAEK5CABCtghAQrQIgEJsCMBCpAlAQqsJQEK/CUAAA0AAAAAAAAAAQAA
AAAAAAABAAAAeAAAAHAAAAACAAAAIAAAAFACAAADAAAAIwAAANACAAAEAAAAAQAAAHQEAAAFAAAA
LwAAAHwEAAAGAAAAAQAAAPQFAAACIAAAeAAAABQGAAABEAAADwAAAMwNAAADEAAAAQAAAEgOAAAB
IAAACQAAAEwOAAAAIAAAAQAAACoTAAAAEAAAAQAAAFQTAAA=
PE_ATTEST_DEX
base64 -d "$TMP/attest.b64" > "$TMP/attest.dex" 2>/dev/null && chmod 0444 "$TMP/attest.dex"

attest() { CLASSPATH="$TMP/attest.dex" app_process /system/bin PeGmsAttest "$@" 2>&1; }

# Whatever happens (an error, Ctrl+C), the temporary keys are deleted again
# and the temporary files removed.
finish() {
    [ -f "$TMP/attest.dex" ] && attest cleanup >/dev/null 2>&1
    rm -rf "$TMP"
}
trap finish EXIT
trap 'exit 130' INT TERM HUP

mask() {
    sed -E \
        -e '/^@@PEATTEST@@ cert/s/serialNumber=[0-9A-Za-z]+/serialNumber=<serial>/g' \
        -e '/^@@PEATTEST@@ /b' \
        -e 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' \
        -e 's/(Account \{name=|[Aa]ccount[Nn]ame[=:] ?|authAccount[=:] ?|account=)[^,} ]+/\1<account>/g' \
        -e 's/ya29\.[A-Za-z0-9._-]+/<token>/g' \
        -e 's/1\/\/0[A-Za-z0-9._-]{10,}/<token>/g' \
        -e 's/aas_et\/[A-Za-z0-9._\/+=-]+/<token>/g' \
        -e 's/oauth2(rt)?_[A-Za-z0-9._\/+=-]+/<token>/g' \
        -e 's/eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*/<jwt>/g' \
        -e 's/(Authorization:( Bearer| Basic| GoogleLogin auth=)?|Bearer|GoogleLogin auth=|Set-Cookie:|Cookie:)[ ]*[^ ,;"]+/\1 <token>/g' \
        -e 's/([A-Za-z_]*([Tt]oken|TOKEN|[Aa]uth|AUTH|[Ss]ecret|SECRET|[Pp]assword|[Pp]asswd|PASSWORD|[Cc]ookie|[Ss]essionId|[Ss]ession_id|SID|LSID|HSID|SSID|[Aa]pi[Kk]ey|[Aa]pi_key|API_KEY|[Cc]redential|[Pp]in[Cc]ode)"?[ ]*[:=][ ]*"?)[^ ,;"&}<>]+/\1<redacted>/g' \
        -e 's/[A-Za-z0-9+\/_=-]{48,}/<blob>/g' \
        -e 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/<mac>/g' \
        -e 's/([Ss]erial([Nn]o|[Nn]umber|_number|_no)?"?[ ]*[=:][ ]*"?)[A-Za-z0-9]{5,}/\1<serial>/g' \
        -e 's/(tel:|sms:|smsto:|[Pp]hone[A-Za-z_]*[=: ]+|[Mm]sisdn[=: ]+|[Ll]ine1[A-Za-z_]*[=: ]+|[Cc]aller[A-Za-z_]*[=: ]+|[Dd]ialed[A-Za-z_]*[=: ]+)[+0-9 ().-]{5,}[0-9]/\1<phone>/g' \
        -e 's/\+[0-9]{1,3}[ .-]?\(?[0-9]{1,4}\)?([ .-]?[0-9]{2,4}){2,4}/<phone>/g' \
        -e 's/\([0-9]{3,4}\)[ .-]?[0-9]{2,4}([ .-]?[0-9]{2,4}){1,2}/<phone>/g' \
        -e 's/(^|[^0-9.])[78][ .-]?\(?[0-9]{3}\)?[ .-]?[0-9]{3}[ .-]?[0-9]{2}[ .-]?[0-9]{2}([^0-9]|$)/\1<phone>\2/g' \
        -e 's/(^|[^0-9.:])[0-9]{3}[ .-][0-9]{3}[ .-]([0-9]{4}|[0-9]{2}[ .-][0-9]{2})([^0-9]|$)/\1<phone>\3/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g' \
        -e 's/(^|[^0-9A-Za-z])[0-9]{14,20}([^0-9A-Za-z]|$)/\1<num>\2/g' \
        -e 's/([Aa]ndroid_?[Ii][Dd][^0-9a-fA-F]{1,4})[0-9a-fA-F]{12,16}/\1<id>/g'
}

section() { echo; echo "===== $* ====="; }
idhash() { [ -n "$1" ] && printf 'pe-gms-diag:%s' "$1" | sha256sum | cut -c1-16; }
keepawake() { input keyevent KEYCODE_WAKEUP >/dev/null 2>&1; }

# The GSF ID (android_id of Gservices). Recent Google Play services keep it in
# their own gservices.db and the GSF provider may return no row, so the
# databases are read directly (sqlite3 is part of userdebug builds) and the
# provider is only the last resort.
gservices_dbs="/data/data/com.google.android.gms/databases/gservices.db /data/data/com.google.android.gsf/databases/gservices.db"
gsf_id() {
    for db in $gservices_dbs; do
        [ -f "$db" ] || continue
        v=$(sqlite3 "$db" "select value from main where name='android_id'" 2>/dev/null | head -1)
        case "$v" in ''|*[!0-9]*|0) ;; *) echo "$v"; return ;; esac
    done
    content query --uri content://com.google.android.gsf.gservices --where "name='android_id'" 2>/dev/null |
        sed -n 's/.*value=\([0-9][0-9]*\).*/\1/p' | head -1
}
checkin_xml=/data/data/com.google.android.gms/shared_prefs/Checkin.xml
checkin_id() {
    grep -i -E '<long name="[^"]*android_?id[^"]*"' "$checkin_xml" 2>/dev/null |
        sed -n 's/.*value="\(-\{0,1\}[0-9][0-9]*\)".*/\1/p' | head -1
}
ce_inode() { dumpsys package "$1" 2>/dev/null | sed -n 's/.*ceDataInode=\([0-9]*\).*/\1/p' | head -1; }
pkg_time() { dumpsys package "$1" 2>/dev/null | sed -n "s/^ *$2=//p" | head -1; }

# Number and boolean values of a shared_prefs file, ids hashed, no strings.
prefs_values() {
    grep -E '<(boolean|int|long|float) name=' "$1" 2>/dev/null | while IFS= read -r line; do
        name=$(echo "$line" | sed -n 's/.*name="\([^"]*\)".*/\1/p')
        value=$(echo "$line" | sed -n 's/.*value="\([^"]*\)".*/\1/p')
        case "$name" in
            *[Aa]ndroid*[Ii][Dd]*|*[Dd]evice[Ii][Dd]*|*[Aa]ccount*) echo "  $name = sha:$(idhash "$value")" ;;
            *) echo "  $name = $value" ;;
        esac
    done | head -"${2:-80}"
}

registration_state() {
    g=$(gsf_id); c=$(checkin_id)
    if [ -n "$g" ]; then
        echo "GSF ID: present, sha:$(idhash "$g"), last digits ...$(echo "$g" | sed 's/.*\(....\)$/\1/')"
    else
        echo "GSF ID: NOT AVAILABLE (no android_id in gservices.db, the GSF provider did not answer)"
    fi
    if [ -n "$c" ]; then
        echo "check-in id of GMS: sha:$(idhash "$c")"
    else
        echo "check-in id of GMS: not found in Checkin.xml"
    fi
    [ -n "$g" ] && [ -n "$c" ] && { [ "$g" = "$c" ] && echo "GSF ID and check-in id: the same" || echo "GSF ID and check-in id: DIFFERENT"; }
    for p in com.google.android.gsf com.google.android.gms com.android.vending; do
        echo "$p: ceDataInode=$(ce_inode $p) firstInstallTime=$(pkg_time $p firstInstallTime) lastUpdateTime=$(pkg_time $p lastUpdateTime)"
    done
    echo "Checkin.xml: $(stat -c 'modify %y' "$checkin_xml" 2>/dev/null)"
    prefs_values "$checkin_xml" 60
    for f in $(ls /data/data/com.google.android.gms/shared_prefs 2>/dev/null | grep -i -E 'complian|certif|droidguard|integrity|attest|uncertified'); do
        echo "GMS prefs $f:"
        prefs_values "/data/data/com.google.android.gms/shared_prefs/$f" 40
    done
    for f in $(ls /data/data/com.android.vending/shared_prefs 2>/dev/null | grep -i -E 'certif|complian|protect|integrity'); do
        echo "Play Store prefs $f:"
        prefs_values "/data/data/com.android.vending/shared_prefs/$f" 40
    done
    echo "Gservices flags (compliance, certification):"
    content query --uri content://com.google.android.gsf.gservices \
        --where "name like '%complian%' or name like '%certif%' or name like '%uncertified%'" 2>/dev/null |
        grep -v -i -E 'android_id|token|account' | head -60
}

# Opens each app from a cold start and records what happened to it.
launch_check() {
    keepawake
    echo "screen: $(dumpsys power 2>/dev/null | grep -m1 -o 'mWakefulness=[A-Za-z]*')"
    dumpsys activity activities 2>/dev/null | grep -m2 -i -o -E 'm?KeyguardShowing=[a-z]*|aodShowing=[a-z]*'
    for p in $APPS; do
        echo
        echo "--- $p"
        if ! pm path "$p" >/dev/null 2>&1; then echo "RESULT: NOT INSTALLED"; continue; fi
        am force-stop "$p" >/dev/null 2>&1
        since=$(date +'%m-%d %H:%M:%S.000')
        monkey -p "$p" -c android.intent.category.LAUNCHER 1 >"$TMP/monkey" 2>&1 || echo "launcher intent failed: $(tail -1 "$TMP/monkey")"
        sleep 5; keepawake; sleep 5
        top=$(dumpsys activity activities 2>/dev/null | grep -m1 -E 'topResumedActivity=|mResumedActivity:|ResumedActivity:' | sed 's/^ *//')
        focus=$(dumpsys window 2>/dev/null | grep -m1 'mCurrentFocus' | sed 's/^ *//')
        pid=$(pidof "$p")
        logcat -d -T "$since" -v threadtime 2>/dev/null > "$TMP/log"
        [ -s "$TMP/log" ] || logcat -d -t 3000 -v threadtime 2>/dev/null > "$TMP/log"
        grep -E "$p|gmscompliance|[Uu]ncertified|[Cc]ertif|AndroidRuntime|ANR in" "$TMP/log" | grep -v -E 'PeGmsAttest|monkey' > "$TMP/applog"
        if echo "$top $focus" | grep -q -i -E 'gmscompliance|UncertifiedDevice'; then
            result="BLOCKED by Google: device not certified (gmscompliance UncertifiedDeviceActivity)"
        elif grep -q "Process: $p" "$TMP/applog"; then
            result="CRASH: $(grep -m1 -A1 "Process: $p" "$TMP/applog" | tail -1 | sed 's/^.*AndroidRuntime: *//')"
        elif grep -q "ANR in $p" "$TMP/applog"; then
            result="ANR (not responding)"
        elif echo "$top $focus" | grep -q "$p/"; then
            result="OPENED: $(echo "$top" | grep -o "$p/[^ }]*")"
        elif [ -z "$pid" ]; then
            result="CLOSED: the process is not running and no window is shown"
        else
            result="UNKNOWN: running (pid $pid), another window on top"
        fi
        echo "RESULT: $result"
        echo "top: $top"
        echo "focus: $focus"
        echo "process: ${pid:-not running}"
        echo "log since the start of the app:"
        tail -n 60 "$TMP/applog" | sed 's/^/  /'
        input keyevent KEYCODE_HOME >/dev/null 2>&1
        sleep 2
    done
}

checkin() {
    before=$(stat -c %Y "$checkin_xml" 2>/dev/null)
    echo "Checkin.xml before: $(stat -c 'modify %y' "$checkin_xml" 2>/dev/null)"
    am broadcast -a android.server.checkin.CHECKIN -p com.google.android.gms >/dev/null 2>&1
    am broadcast -a android.server.checkin.CHECKIN -p com.google.android.gsf >/dev/null 2>&1
    i=0
    while [ $i -lt 12 ]; do
        sleep 5; keepawake; i=$((i + 1))
        now=$(stat -c %Y "$checkin_xml" 2>/dev/null)
        [ -n "$now" ] && [ "$now" != "$before" ] && break
    done
    echo "Checkin.xml after $((i * 5)) s: $(stat -c 'modify %y' "$checkin_xml" 2>/dev/null)"
    [ "$(stat -c %Y "$checkin_xml" 2>/dev/null)" != "$before" ] && echo "check-in: Checkin.xml was updated" || echo "check-in: no change of Checkin.xml within 60 s"
}

echo "PixelExperience Google services diagnostics: about four minutes, keep the screen on."
echo "Report: $OUT"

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
tr ' ' '\n' < /proc/cmdline 2>/dev/null | grep -E 'selinux|verifiedboot|androidboot\.(hwc|mode)'
grep -E 'selinux|verifiedboot|androidboot\.hwc' /proc/bootconfig 2>/dev/null

section "Google properties"
getprop | grep -E '^\[ro\.(com\.google\.[a-z.]+|opa\.[a-z_.]+|setupwizard\.[a-z_.]+|error\.receiver\.system\.apps|atrace\.core\.services)\]'
getprop | grep -E '^\[(ro|persist)\.pe\.' | head -40

section "root and modules (names only)"
for d in /data/adb/magisk /data/adb/ksu /data/adb/ap /data/adb/modules; do [ -e "$d" ] && echo "present: $d"; done
ls /data/adb/modules 2>/dev/null | sed 's/^/module: /'
for f in /system/bin/su /system/xbin/su /sbin/su /debug_ramdisk/su; do [ -e "$f" ] && echo "present: $f"; done
echo "su domain: $(cat /proc/self/attr/current 2>/dev/null)"

section "Google packages"
for p in $PKGS; do
    echo "--- $p"
    dumpsys package "$p" | grep -E '^ +(versionCode|versionName|codePath|resourcePath|apexModuleName|firstInstallTime|lastUpdateTime|installerPackageName|installInitiatingPackageName|pkgFlags|privateFlags|signatures|dataDir|targetSdk|minSdk|User 0:)' | head -24
done
section "APEX of GMS"
pm list packages --apex-only 2>/dev/null | grep -i google
ls -l /apex 2>/dev/null | grep -i google
ls -l /data/apex/active /data/apex/decompressed 2>/dev/null | grep -i google
section "disabled or uninstalled-for-user Google packages"
pm list packages -d 2>/dev/null | grep -i -E 'google|vending|chrome'
pm list packages -u 2>/dev/null | grep -i -E 'google|vending|chrome' | sort > "$TMP/u"
pm list packages 2>/dev/null | sort > "$TMP/i"
comm -23 "$TMP/u" "$TMP/i" | sed 's/^/uninstalled-for-user: /'

section "permissions and privapp allowlists of GMS"
for p in com.google.android.gms com.google.android.gsf com.android.vending; do
    echo "--- $p: permissions not granted"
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

section "hardware key attestation (two temporary keys, always deleted)"
attest > "$TMP/attest.out"
head -n 150 "$TMP/attest.out" | sed 's/^/@@PEATTEST@@ /'
echo "separate cleanup run:"
attest cleanup > "$TMP/attest.out"
sed 's/^/@@PEATTEST@@ /' "$TMP/attest.out"

section "Google registration BEFORE the check-in"
registration_state

section "app launch check BEFORE the check-in"
launch_check

section "forced check-in"
checkin

section "Google registration AFTER the check-in"
registration_state

section "app launch check AFTER the check-in"
launch_check

section "history of runs (hashed ids; compare runs before and after an update)"
g=$(gsf_id); c=$(checkin_id)
echo "$STAMP | build=$(getprop ro.build.version.incremental) | fp=$(getprop ro.build.fingerprint) | gsf=sha:$(idhash "$g") | checkin=sha:$(idhash "$c") | gsf_ce=$(ce_inode com.google.android.gsf) | gms_ce=$(ce_inode com.google.android.gms) | vending_ce=$(ce_inode com.android.vending) | gsf_first=$(pkg_time com.google.android.gsf firstInstallTime)" >> "$HIST"
cat "$HIST"

section "SELinux denials (unique)"
{ dmesg 2>/dev/null; logcat -d -b all 2>/dev/null; } | grep 'avc: *denied' |
    sed -E 's/.*avc: *denied *\{([^}]*)\}.*comm="([^"]*)".*scontext=([^ ]+) tcontext=([^ ]+) tclass=([^ ]+).*/\3 -> \4 : \5 {\1} comm=\2/' |
    sed -E 's/:c[0-9]+(,c[0-9]+)*//g' | sort | uniq -c | sort -rn | head -400

section "log: Google certification, check-in, integrity, keystore"
logcat -d -b main,system,crash,events -v threadtime 2>/dev/null | grep -i -E \
    'gmscompliance|uncertif|DeviceCertification|certif|CheckinTask|CheckinService|Checkin|droidguard|integrity|SafetyNet|attest|keystore2|keymint|keymaster|km_compat|secureclock|sharedsecret|gatekeeper|GmsCore|Gservices|Finsky|PackageManager.*(gms|gsf|vending)|apexd.*google|FATAL' |
    tail -n 2500

section "log: crashes"
logcat -d -b crash -v threadtime 2>/dev/null | tail -n 400

section "done"
echo "Collected: $(date)"
} 2>&1 | mask | sed 's/^@@PEATTEST@@ //' > "$OUT"

monkey -p com.termux -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1
echo "DONE: $OUT"
