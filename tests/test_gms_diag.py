# SPDX-License-Identifier: Apache-2.0
"""tools/gmsdiag: the one-command diagnostics of the Google services on the phone.

pe_gms_diag.sh runs as root on the device, writes a new dated report in
/sdcard/Download/pe_gms_diag (never overwriting one), masks personal data,
checks how the Play Store, Photos, the Google app and Chrome start, records the
Google registration state before and after a forced check-in, and embeds
classes.dex of PeGmsAttest.smali, the hardware key attestation check, whose two
temporary keys are always deleted.
"""
import base64
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "gmsdiag"
SCRIPT = TOOLS / "pe_gms_diag.sh"
SMALI = TOOLS / "PeGmsAttest.smali"
TEXT = SCRIPT.read_text()


def function(name: str) -> str:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", TEXT, re.S | re.M)
    assert m, name
    return m.group(0)


def run_bash(script: str, stdin: str = "") -> str:
    p = subprocess.run(["bash", "-c", script], input=stdin, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout


class ScriptTest(unittest.TestCase):
    def test_script_parses(self):
        for shell in ("bash", "dash"):
            if shutil.which(shell):
                p = subprocess.run([shell, "-n", str(SCRIPT)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_root_only(self):
        self.assertIn('if [ "$(id -u)" != 0 ]', TEXT)

    def test_dated_reports_never_overwritten(self):
        self.assertIn("DIR=/sdcard/Download/pe_gms_diag", TEXT)
        self.assertIn('STAMP=$(date +%Y%m%d_%H%M%S)', TEXT)
        self.assertIn('OUT="$DIR/pe_gms_diag_$STAMP.txt"', TEXT)
        self.assertIn('while [ -e "$OUT" ]', TEXT)
        self.assertIn('>> "$HIST"', TEXT)            # the history is appended
        self.assertIn('| mask | sed', TEXT)

    def test_launch_check_of_the_four_apps(self):
        apps = re.search(r'^APPS="([^"]*)"', TEXT, re.M).group(1).split()
        self.assertEqual(apps, ["com.android.vending", "com.google.android.apps.photos",
                                "com.google.android.googlequicksearchbox", "com.android.chrome"])
        body = function("launch_check")
        for result in ("BLOCKED by Google", "CRASH", "ANR", "OPENED", "CLOSED", "NOT INSTALLED"):
            self.assertIn(result, body)
        self.assertIn("UncertifiedDevice", body)

    def test_registration_before_and_after_the_checkin(self):
        order = [TEXT.index(s) for s in (
            'section "Google registration BEFORE the check-in"',
            'section "app launch check BEFORE the check-in"',
            'section "forced check-in"',
            'section "Google registration AFTER the check-in"',
            'section "app launch check AFTER the check-in"')]
        self.assertEqual(order, sorted(order))

    def test_no_secrets_are_read(self):
        # The check-in token and the accounts are never read; string prefs are never dumped.
        self.assertNotIn("securityToken", TEXT)
        self.assertNotIn("accounts.db", TEXT)
        self.assertNotIn("dumpsys account", TEXT)
        self.assertIn("<(boolean|int|long|float) name=", function("prefs_values"))


class MaskTest(unittest.TestCase):
    SECRETS = {
        "user someone@example.com": "someone@example.com",
        "Account {name=johnsmith, type=com.google}": "johnsmith",
        "token ya29.a0AfH6SMBx-secret.value": "ya29.",
        "refresh 1//0gAbCdEfGhIjKlMnOpQr": "1//0g",
        "aas_et/AKppINbxyz123": "aas_et/AKpp",
        "jwt eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcdefgh": "eyJhbGci",
        "Authorization: Bearer abc.def.ghi": "abc.def.ghi",
        "Cookie: SID=abcdef": "abcdef",
        "securityToken=1234567890abcdef": "1234567890abcdef",
        'accessToken: "qwerty"': "qwerty",
        "password=hunter2": "hunter2",
        "mac 3c:5a:b4:01:02:03": "3c:5a:b4",
        "serialNumber=ABCDEF12345": "ABCDEF12345",
        "imei 861234567890123": "861234567890123",
        '<long name="x" value="3987654321098765432" />': "3987654321098765432",
        "android_id: 3a5b9c0d1e2f3a4b": "3a5b9c0d1e2f3a4b",
        "phone +7 916 123-45-67": "916 123",
        "phone +79161234567": "79161234567",
        "phone +1 (650) 253-0000": "253-0000",
        "phone +44 20 7946 0958": "7946",
        "ru 89161234567": "89161234567",
        "ru 8-916-123-45-67": "916-123",
        "local (916) 123-45-67": "123-45-67",
        "local 650-253-0000": "650-253-0000",
        "local 916 123 45 67": "916 123 45 67",
        "tel:+79161234567": "79161234567",
        "msisdn: 9161234567": "9161234567",
        "blob AbCdEfGhIjKlMnOpQrStUvWxYz0123456789AbCdEfGhIjKlMnOp": "AbCdEfGhIjKlMnOpQrStUvWxYz",
    }
    KEEP = [
        "ts 1766350000000 versionCode=254832038 minSdk=31",
        "date 2026-12-21 21:12:00.123 ver 26.48.31 (190400-123)",
        "firstInstallTime=2026-11-30 21:42:10 ceDataInode=12345",
        "[ro.build.fingerprint]: [POCO/aosp_mondrian/mondrian:17/CP2A.260605.016/20261221.120000:userdebug/test-keys]",
        "authority=com.google.android.gsf.gservices pkgFlags=[ SYSTEM HAS_CODE ]",
        "@@PEATTEST@@ root subject=serialNumber=f92009e853b6b045",
        "@@PEATTEST@@ root der_b64=MIIFHDCCAwSgAwIBAgIJAPHBcqaZ6vUdMA0+79161234567/89161234567ABCDEF",
        "@@PEATTEST@@ cert0 attestation_ext=0481a73081a4020164a79161234567b0a01010402",
    ]

    def mask(self, lines):
        return run_bash(function("mask") + "mask", "\n".join(lines) + "\n").splitlines()

    def test_secrets_are_masked(self):
        out = self.mask(list(self.SECRETS))
        for line, (sample, secret) in zip(out, self.SECRETS.items()):
            self.assertNotIn(secret, line, sample)

    def test_useful_values_stay(self):
        self.assertEqual(self.mask(self.KEEP), self.KEEP)

    def test_device_certificate_serials_are_masked(self):
        out = self.mask(["@@PEATTEST@@ cert1 subject=serialNumber=2b4c6d8e,CN=Droid CA3"])
        self.assertNotIn("2b4c6d8e", out[0])


class RegistrationStateTest(unittest.TestCase):
    """A run of registration_state() against a mocked phone: no raw id is ever printed."""

    def test_raw_ids_never_printed(self):
        with tempfile.TemporaryDirectory() as tmp:
            checkin = Path(tmp) / "Checkin.xml"
            checkin.write_text(
                '<map>\n<long name="CheckinTask_androidId" value="3987654321098765432" />\n'
                '<long name="CheckinService_lastCheckinSuccessTime" value="1766350000000" />\n'
                '<string name="CheckinTask_securityToken">supersecret</string>\n</map>\n')
            helpers = TEXT[TEXT.index("section() {"):TEXT.index("registration_state() {")]
            script = (
                'content() { echo "Row: 0 name=android_id, value=3987654321098765432"; }\n'
                'dumpsys() { echo "    User 0: ceDataInode=4242 installed=true"; }\n'
                + helpers + function("registration_state")
                + f"checkin_xml={checkin}\nregistration_state\n")
            out = run_bash(script)
        self.assertNotIn("3987654321098765432", out)
        self.assertNotIn("supersecret", out)
        self.assertIn("GSF ID: present, sha:", out)
        self.assertIn("last digits ...5432", out)
        self.assertIn("GSF ID and check-in id: the same", out)
        self.assertIn("CheckinService_lastCheckinSuccessTime = 1766350000000", out)

    def test_gsf_id_from_gservices_db_when_the_provider_is_empty(self):
        # Recent Google Play services: the GSF provider returns no row, the id
        # is in the gservices.db of GMS.
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "gservices.db"
            db.write_text("")
            helpers = TEXT[TEXT.index("section() {"):TEXT.index("registration_state() {")]
            script = (
                'content() { echo "No result found."; }\n'
                'sqlite3() { [ "$1" = "' + str(db) + '" ] && echo 3987654321098765432; }\n'
                'dumpsys() { :; }\n'
                + helpers + function("registration_state")
                + f"gservices_dbs={db}\ncheckin_xml={tmp}/none.xml\nregistration_state\n")
            out = run_bash(script)
        self.assertNotIn("3987654321098765432", out)
        self.assertIn("GSF ID: present, sha:", out)
        self.assertIn("last digits ...5432", out)

    def test_gsf_id_missing(self):
        helpers = TEXT[TEXT.index("section() {"):TEXT.index("registration_state() {")]
        script = ('content() { echo "No result found."; }\nsqlite3() { :; }\ndumpsys() { :; }\n'
                  + helpers + function("registration_state")
                  + "gservices_dbs=/nonexistent\ncheckin_xml=/nonexistent\nregistration_state\n")
        self.assertIn("GSF ID: NOT AVAILABLE", run_bash(script))


class AttestationTest(unittest.TestCase):
    def embedded_dex(self) -> bytes:
        m = re.search(r"<<'PE_ATTEST_DEX'\n(.*?)\nPE_ATTEST_DEX\n", TEXT, re.S)
        self.assertTrue(m)
        return base64.b64decode(m.group(1))

    def test_embedded_dex_is_the_attestation_check(self):
        dex = self.embedded_dex()
        self.assertTrue(dex.startswith(b"dex\n0"))
        for s in (b"LPeGmsAttest;", b"1.3.6.1.4.1.11129.2.1.17", b"pe_gms_diag_attest",
                  b"pe_gms_diag_ids", b"cleanup"):
            self.assertIn(s, dex)

    def test_both_keys_are_always_deleted(self):
        smali = SMALI.read_text()
        main = smali[smali.index(".method public static main("):]
        # The cleanup runs before the checks, after them (both checks catch
        # Throwable), and alone in "cleanup" mode.
        self.assertIn('const-string v0, "before"', main)
        self.assertIn('const-string v0, "after"', main)
        self.assertIn('const-string v1, "cleanup"', main)
        self.assertEqual(main.count(".catch Ljava/lang/Throwable;"), 3)
        cleanup = smali[smali.index(".method private static cleanup("):smali.index(".method public static main(")]
        self.assertIn('"pe_gms_diag_attest"', cleanup)
        self.assertIn('"pe_gms_diag_ids"', cleanup)
        self.assertIn("deleteEntry", smali[smali.index(".method private static cleanupOne("):])
        # The script calls the cleanup again in its own process and on exit,
        # and never cuts the check short with a pipe.
        self.assertIn("attest cleanup", function("finish"))
        self.assertIn("trap finish EXIT", TEXT)
        self.assertIn('attest > "$TMP/attest.out"', TEXT)
        self.assertNotRegex(TEXT, r"\battest \|")


if __name__ == "__main__":
    unittest.main()
