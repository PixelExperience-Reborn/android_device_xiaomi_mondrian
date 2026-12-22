# SPDX-License-Identifier: Apache-2.0
"""tools/avcdiag: the one-command report of the SELinux denials on the phone.

pe_avc_diag.sh runs as root on the device, writes a new dated report in
/sdcard/Download/pe_avc_diag, reduces every denial to its types, class,
permissions and system object, and keeps personal data out: no app process
names, no names of app or user data, no package-like names.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "avcdiag" / "pe_avc_diag.sh"
TEXT = SCRIPT.read_text()


def function(name: str) -> str:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", TEXT, re.S | re.M)
    assert m, name
    return m.group(0)


def run(functions: list[str], call: str, stdin: str) -> str:
    script = "".join(function(f) for f in functions) + call
    p = subprocess.run(["bash", "-c", script], input=stdin, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout


SAMPLE = """\
[   12.3] type=1400 audit(1.1:45): avc:  denied  { read write } for  comm="vendor.qti.hard" name="kgsl-3d0" dev="tmpfs" ino=123 scontext=u:r:vendor_hal_perf_default:s0 tcontext=u:object_r:device:s0 tclass=chr_file permissive=1
12-22 14:45:23.123  1234  1234 E SELinux : avc:  denied  { find } for pid=4321 uid=1001 name=vendor.qti.hardware.dpmservice scontext=u:r:radio:s0 tcontext=u:object_r:vendor_dpmservice:s0 tclass=service_manager permissive=0
12-22 14:45:23.200  1234  1234 W Thread  : type=1400 audit(0.0:7): avc:  denied  { search } for  comm="ChatThread" name="org.example.chat" dev="dm-48" ino=55 scontext=u:r:untrusted_app:s0:c123,c256,c512,c768 tcontext=u:object_r:system_data_file:s0 tclass=dir permissive=0 app=org.example.chat
[   13.0] avc:  denied  { set } for property=persist.vendor.camera.foo pid=900 uid=1047 gid=1005 scontext=u:r:hal_camera_default:s0 tcontext=u:object_r:vendor_camera_prop:s0 tclass=property_service permissive=1
[   14.0] avc:  denied  { ioctl } for  comm="sensors" path="/dev/adsprpc-smd" dev="tmpfs" ino=1 ioctlcmd=0x5208 scontext=u:r:vendor_sensors:s0 tcontext=u:object_r:vendor_qdsp_device:s0 tclass=chr_file permissive=1
[   15.0] avc:  denied  { read } for  comm="cam" path="/data/user/0/org.example.x/cache/f.jpg" dev="dm-48" scontext=u:r:platform_app_36:s0:c512,c768 tcontext=u:object_r:app_data_file:s0:c1,c2 tclass=file permissive=0
[   16.0] avc:  denied  { find } for interface=vendor.xiaomi.hardware.misys::IMiSys sid=u:r:platform_app_36:s0 pid=1 scontext=u:r:platform_app_36:s0:c512,c768 tcontext=u:object_r:default_android_hwservice:s0 tclass=hwservice_manager permissive=0
[   17.0] avc:  denied  { getattr } for  comm="dex2oat64" path="/data/dalvik-cache/arm64/data@app@~~x@org.example.y-1@base.apk@classes.dex" dev="dm-48" scontext=u:r:dex2oat:s0 tcontext=u:object_r:system_file:s0 tclass=file permissive=1
[   18.0] avc:  denied  { read write } for  comm="vendor.qti.hard" name="kgsl-3d0" dev="tmpfs" ino=124 scontext=u:r:vendor_hal_perf_default:s0 tcontext=u:object_r:device:s0 tclass=chr_file permissive=1
"""


class ScriptTest(unittest.TestCase):
    def test_script_parses(self):
        for shell in ("bash", "dash"):
            if shutil.which(shell):
                p = subprocess.run([shell, "-n", str(SCRIPT)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_root_only_and_dated_reports(self):
        self.assertIn('if [ "$(id -u)" != 0 ]', TEXT)
        self.assertIn("DIR=/sdcard/Download/pe_avc_diag", TEXT)
        self.assertIn('OUT="$DIR/pe_avc_diag_$STAMP.txt"', TEXT)
        self.assertIn('while [ -e "$OUT" ]', TEXT)
        self.assertIn('| mask > "$OUT"', TEXT)
        self.assertIn("trap 'rm -rf \"$TMP\"' EXIT", TEXT)

    def test_sources_of_the_whole_boot(self):
        for source in ("dmesg", "logcat -d -b all", '"$BOOTLOG"/logcat.txt*', '"$BOOTLOG/last_kmsg.txt"'):
            self.assertIn(source, TEXT)
        self.assertIn("BOOTLOG=/metadata/pe_bootlog", TEXT)
        rc = (ROOT.parent / "android_device_xiaomi_sm8450-common" / "rootdir" / "etc" / "init" / "debug" / "pe_bootlog.rc")
        if rc.is_file():
            self.assertIn("/metadata/pe_bootlog/logcat.txt", rc.read_text())
            self.assertIn("/metadata/pe_bootlog/last_kmsg.txt", rc.read_text())

    def records(self):
        out = run(["avc_records"], "avc_records\n", SAMPLE)
        return [line.split("\t") for line in out.splitlines()]

    def test_records(self):
        r = self.records()
        self.assertEqual(len(r), 9)
        self.assertTrue(all(len(x) == 8 for x in r))
        self.assertEqual(r[0], ["read write", "vendor_hal_perf_default", "device", "chr_file",
                                "name=kgsl-3d0", "tmpfs", "vendor.qti.hard", "1"])
        self.assertEqual(r[1][:5], ["find", "radio", "vendor_dpmservice", "service_manager",
                                    "service=vendor.qti.hardware.dpmservice"])
        self.assertEqual(r[3][4], "property=persist.vendor.camera.foo")
        self.assertEqual(r[4][4], "path=/dev/adsprpc-smd ioctlcmd=0x5208")
        self.assertEqual(r[6][4], "interface=vendor.xiaomi.hardware.misys::IMiSys")
        self.assertEqual(r[6][1], "platform_app_36")        # MLS categories dropped

    def test_personal_data_left_out(self):
        out = run(["avc_records"], "avc_records\n", SAMPLE)
        for private in ("org.example", "ChatThread", "f.jpg", '"cam"'):
            self.assertNotIn(private, out)
        r = self.records()
        self.assertEqual((r[2][4], r[2][6]), ("<user data>", "<app>"))
        self.assertEqual((r[5][4], r[5][6]), ("<user data>", "<app>"))
        self.assertEqual(r[7][4], "<user data>")             # a package name in a system path
        self.assertEqual(r[6][6], "<app>")

    def test_unique_records_and_allow_rules(self):
        fns = ["avc_records", "unique_records", "allow_rules"]
        unique = run(fns, "avc_records | unique_records\n", SAMPLE).splitlines()
        self.assertEqual(len(unique), 8)
        self.assertTrue(unique[0].startswith("2\tread write\tvendor_hal_perf_default\tdevice\t"))
        rules = run(fns, "avc_records | allow_rules\n", SAMPLE).splitlines()
        self.assertIn("allow vendor_hal_perf_default device:chr_file { read write };", rules)
        self.assertIn("allow radio vendor_dpmservice:service_manager { find };   # blocked", rules)
        self.assertEqual(rules, sorted(rules))

    def test_mask(self):
        out = run(["mask"], "mask\n", "a user@example.org b +7 912 345 67 89 c 00:11:22:33:44:55 d 123456789012345\n")
        self.assertEqual(out, "a <email> b <phone> c <mac> d <num>\n")

    def test_init_problems_hide_app_command_lines(self):
        line = "init: Control message: Could not find 'x' for ctl.start from pid: 77 (org.example.app)\n"
        out = run(["init_problems"], "init_problems\n", line)
        self.assertNotIn("org.example", out)
        self.assertIn("from pid: 77 (<app>)", out)


if __name__ == "__main__":
    unittest.main()
