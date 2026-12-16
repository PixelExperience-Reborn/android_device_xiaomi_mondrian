# SPDX-License-Identifier: Apache-2.0
"""The property types of the PE switches (sepolicy/system_ext).

System apps set the switches (persist.sys.pe.*) and vendor services of this tree
apply them. A persist.sys. property is a system_prop, a core_property_type that no
vendor domain may read (compatible_property_only in system/sepolicy
private/property.te), so each switch has a system restricted type exported in
system_ext public: only coredomain sets it, the vendor policy can name and read it."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# property -> (type, vendor reader domain); system_app sets every one.
SWITCHES = {
    "persist.sys.pe.partial_update": ("pe_partial_update_prop", "display_partial_update"),
    "persist.sys.pe.touch_high_polling_rate": ("pe_touch_polling_prop", "touch_polling"),
}
# The resolution in use as HyperOS publishes it: ScreenResolution (system_app) sets it, MIUI
# Camera (priv_app) reads it; no vendor domain does, so the type is system internal.
MIUI_RESOLUTION = ("persist.sys.miui_resolution", "miui_resolution_prop")


def read(path):
    return (ROOT / path).read_text()


def rules(text):
    """The policy lines of a .te or contexts file, without comments."""
    return [line.split("#", 1)[0].strip() for line in text.splitlines() if line.split("#", 1)[0].strip()]


class PeSwitchPropertiesTest(unittest.TestCase):
    def test_board_config_adds_system_ext_policy(self):
        board = read("BoardConfig.mk")
        self.assertIn("SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/system_ext/public", board)
        self.assertIn("SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/system_ext/private", board)
        # BOARD_PLAT_*_SEPOLICY_DIR are obsolete (build/make core/config.mk).
        self.assertNotIn("BOARD_PLAT_PUBLIC_SEPOLICY_DIR", board)
        self.assertNotIn("BOARD_PLAT_PRIVATE_SEPOLICY_DIR", board)

    def test_types_are_system_restricted(self):
        public = rules(read("sepolicy/system_ext/public/property.te"))
        self.assertEqual(sorted(public), sorted(f"system_restricted_prop({t})" for t, _ in SWITCHES.values()))

    def test_exact_labels(self):
        contexts = [line.split() for line in rules(read("sepolicy/system_ext/private/property_contexts"))]
        name, prop_type = MIUI_RESOLUTION
        self.assertEqual(
            sorted(contexts),
            sorted([[name, f"u:object_r:{t}:s0", "exact", "bool"] for name, (t, _) in SWITCHES.items()]
                   + [[name, f"u:object_r:{prop_type}:s0", "exact", "string"]]))

    def test_miui_resolution_is_system_internal(self):
        name, prop_type = MIUI_RESOLUTION
        self.assertEqual(rules(read("sepolicy/system_ext/private/property.te")),
                         [f"system_internal_prop({prop_type})"])
        self.assertEqual(rules(read("sepolicy/system_ext/private/priv_app.te")),
                         [f"get_prop(priv_app, {prop_type})"])
        for path in sorted((ROOT / "sepolicy").glob("*/*.te")):
            if path.parent.name != "system_ext":
                self.assertNotIn(prop_type, path.read_text(), path)

    def test_system_apps_set_them(self):
        # ScreenResolution and Settings run as the system uid (system_app).
        te = rules(read("sepolicy/system_ext/private/system_app.te"))
        self.assertEqual(sorted(te), sorted([f"set_prop(system_app, {t})" for t, _ in SWITCHES.values()]
                                            + [f"set_prop(system_app, {MIUI_RESOLUTION[1]})"]))

    def test_vendor_services_read_them(self):
        for name, (prop_type, reader) in SWITCHES.items():
            te = rules(read(f"sepolicy/vendor/{reader}.te"))
            self.assertIn(f"get_prop({reader}, {prop_type})", te, name)

    def test_no_vendor_domain_reads_system_prop(self):
        for path in sorted((ROOT / "sepolicy").glob("*/*.te")):
            if path.parent.name == "system_ext":
                continue
            for rule in rules(path.read_text()):
                self.assertNotRegex(rule, r"\bsystem_prop\b", f"{path.relative_to(ROOT)}: {rule}")


if __name__ == "__main__":
    unittest.main()
