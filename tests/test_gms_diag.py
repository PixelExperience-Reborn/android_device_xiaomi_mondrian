# SPDX-License-Identifier: Apache-2.0
"""tools/gmsdiag: the one-command diagnostics of the Google services on the phone.

pe_gms_diag.sh runs as root on the device, writes /sdcard/Download/pe_gms_diag.txt
and masks personal data; it embeds classes.dex of PeGmsAttest.smali, the hardware
key attestation check run with app_process.
"""
import base64
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "gmsdiag"
SCRIPT = TOOLS / "pe_gms_diag.sh"


def embedded_dex() -> bytes:
    text = SCRIPT.read_text()
    m = re.search(r"<<'PE_ATTEST_DEX'\n(.*?)\nPE_ATTEST_DEX\n", text, re.S)
    assert m, "no embedded dex"
    return base64.b64decode(m.group(1))


class GmsDiagTest(unittest.TestCase):
    def test_script_parses(self):
        for shell in ("bash", "dash"):
            if shutil.which(shell):
                p = subprocess.run([shell, "-n", str(SCRIPT)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_embedded_dex_is_the_attestation_check(self):
        dex = embedded_dex()
        self.assertTrue(dex.startswith(b"dex\n0"))
        self.assertIn(b"LPeGmsAttest;", dex)
        self.assertIn(b"1.3.6.1.4.1.11129.2.1.17", dex)
        self.assertTrue((TOOLS / "PeGmsAttest.smali").is_file())

    def test_output_and_root(self):
        text = SCRIPT.read_text()
        self.assertIn("OUT=/sdcard/Download/pe_gms_diag.txt", text)
        self.assertIn('if [ "$(id -u)" != 0 ]', text)
        self.assertIn('| mask > "$OUT"', text)

    def test_personal_data_is_masked(self):
        text = SCRIPT.read_text()
        func = re.search(r"^mask\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)
        sample = "\n".join([
            "user someone@example.com",
            "imei 861234567890123",
            '<long name="x" value="3987654321098765432" />',
            "call +79161234567",
            "android_id: 3a5b9c0d1e2f3a4b",
            "ts 1766350000000",
        ])
        p = subprocess.run(["bash", "-c", func + "\nmask"], input=sample, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout
        for secret in ("someone@example.com", "861234567890123", "3987654321098765432",
                       "79161234567", "3a5b9c0d1e2f3a4b"):
            self.assertNotIn(secret, out)
        self.assertIn("1766350000000", out)  # time stamps stay

    def test_gsf_id_shows_last_digits_only(self):
        self.assertIn(r"s/value=[0-9]*([0-9]{4})/value=...\1/", SCRIPT.read_text())

    def test_no_secrets_are_read(self):
        text = SCRIPT.read_text()
        # The check-in token and the accounts database are never read.
        self.assertNotIn("securityToken", text)
        self.assertNotIn("accounts.db", text)
        self.assertNotIn("dumpsys account", text)


if __name__ == "__main__":
    unittest.main()
