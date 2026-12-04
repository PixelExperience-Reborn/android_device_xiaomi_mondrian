# SPDX-License-Identifier: Apache-2.0
"""The vendor policy ported from HyperOS (sepolicy/hyperos, tools/sepolicy_port)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HYPEROS = ROOT / "sepolicy/hyperos"
COMMON = next((p for p in (ROOT.parent / "sm8450-common", ROOT.parent / "android_device_xiaomi_sm8450-common",
                           ROOT / ".ci/android_device_xiaomi_sm8450-common") if p.is_dir()), None)


def declared(path):
    text = path.read_text()
    names = re.findall(r"(?m)^\s*type ([\w-]+)\s*[,;]", text) + re.findall(r"(?m)^\s*attribute ([\w-]+)\s*;", text)
    for hal in re.findall(r"(?m)^\s*hal_attribute\((\w+)\)", text):
        names += [f"hal_{hal}", f"hal_{hal}_client", f"hal_{hal}_server"]
    return names


class HyperosPolicyTest(unittest.TestCase):
    def test_core_data_entries_use_core_data_types(self):
        # Treble (as TestCoreDataTypeViolations): outside /data/vendor a /data entry needs a
        # core_data_file_type type; a type the port declares must say so in hyperos.te
        te = (HYPEROS / "hyperos.te").read_text()
        ported = set(re.findall(r"(?m)^type ([\w-]+);", te))
        core = set(re.findall(r"(?m)^typeattribute ([\w-]+) core_data_file_type;", te))
        for line in (HYPEROS / "file_contexts").read_text().splitlines():
            if not line.strip() or line.startswith("#") or not line.startswith("/data"):
                continue
            if re.match(r"/data/vendor(_ce|_de)?(/|\(|$)", line):
                continue
            t = re.search(r"u:object_r:([\w-]+):s0", line).group(1)
            self.assertTrue(t not in ported or t in core, line)

    def test_declarations_come_before_their_use(self):
        # checkpolicy rejects a typeattribute or a rule that names a type or attribute declared
        # further down, which CIL does not care about
        rank = {"attribute": 0, "type": 1, "typeattribute": 2, "expandattribute": 2}
        last = 0
        for n, line in enumerate((HYPEROS / "hyperos.te").read_text().splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            r = rank.get(line.split(" ", 1)[0], 3)
            self.assertGreaterEqual(r, last, f"hyperos.te:{n} {line[:60]} comes after a later group")
            last = r

    def test_board_config_adds_the_directory(self):
        self.assertIn("BOARD_VENDOR_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/hyperos",
                      (ROOT / "BoardConfig.mk").read_text())

    def test_files(self):
        for name in ("hyperos.te", "genfs_contexts", "file_contexts", "property_contexts",
                     "hwservice_contexts", "service_contexts", "vndservice_contexts"):
            self.assertTrue((HYPEROS / name).is_file(), name)

    def test_no_type_declared_twice(self):
        names = declared(HYPEROS / "hyperos.te")
        self.assertEqual(len(names), len(set(names)))
        others = set()
        for tree in [ROOT] + ([COMMON] if COMMON else []):
            for te in (tree / "sepolicy").rglob("*.te"):
                if te.parent != HYPEROS:
                    others |= set(declared(te))
        self.assertFalse(set(names) & others)

    def test_platform_names_are_unversioned(self):
        text = (HYPEROS / "hyperos.te").read_text()
        self.assertIsNone(re.search(r"_(31_0|202604)\b", text))
        self.assertNotIn("base_typeattr", text)
        self.assertNotIn("pe_hyperos_", text)

    def test_context_types_have_their_attribute(self):
        # checkfc rejects a context whose type lacks the attribute of its file, so the types
        # declared here have to get it here
        text = (HYPEROS / "hyperos.te").read_text()
        te = set(declared(HYPEROS / "hyperos.te"))
        attrs = {}
        for t, a in re.findall(r"(?m)^typeattribute ([\w-]+) ([\w-]+);", text):
            attrs.setdefault(t, set()).add(a)
        need = {"file_contexts": {"file_type", "dev_type", "fs_type"},
                "property_contexts": {"property_type"},
                "hwservice_contexts": {"hwservice_manager_type"},
                "service_contexts": {"service_manager_type"},
                "vndservice_contexts": {"vndservice_manager_type"}}
        checked = 0
        for name, wanted in need.items():
            for line in (HYPEROS / name).read_text().splitlines():
                m = re.search(r"u:object_r:([\w-]+):s0", line)
                if m and not line.startswith("#") and m.group(1) in te:
                    checked += 1
                    self.assertTrue(attrs.get(m.group(1), set()) & wanted, f"{name}: {m.group(1)}")
        self.assertGreater(checked, 0)

    def test_no_entry_of_system_sepolicy_vendor(self):
        # Every vendor build already has these keys from system/sepolicy/vendor/vndservice_contexts,
        # and checkfc fails on a second copy; emit.py needs the contexts of a running build to
        # leave out the rest of system/sepolicy/vendor
        keys = {l.split()[0] for l in (HYPEROS / "vndservice_contexts").read_text().splitlines()
                if l.strip() and not l.startswith("#")}
        self.assertFalse(keys & {"manager", "*"})

    def test_no_entry_repeats_one_of_the_tree(self):
        for name in ("file_contexts", "property_contexts", "hwservice_contexts", "service_contexts"):
            ours = set()
            for d in [ROOT / "sepolicy/vendor", ROOT / "sepolicy/source"] + (
                    [COMMON / "sepolicy/vendor", COMMON / "sepolicy/source"] if COMMON else []):
                f = d / name
                if f.is_file():
                    ours |= {l.split()[0] for l in f.read_text().splitlines() if l.strip() and not l.startswith("#")}
            mine = [l.split()[0] for l in (HYPEROS / name).read_text().splitlines() if l.strip() and not l.startswith("#")]
            self.assertEqual(len(mine), len(set(mine)), name)
            self.assertFalse(set(mine) & ours, name)


if __name__ == "__main__":
    unittest.main()
