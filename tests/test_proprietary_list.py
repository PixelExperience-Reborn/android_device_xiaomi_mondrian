"""Contract for the mondrian device-specific proprietary file list.

The list is consumed by device/xiaomi/sm8450-common/tools/extract_proprietary.py,
which reproduces every file from the pinned official OTA and checks its SHA-256.
"""
import os
from pathlib import Path
import re
import struct
import unittest

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "proprietary-files.txt"
# <file>[:<installed path>][;<extract-utils argument>...]|<sha256>, as tools/extract_proprietary.py
# reads it; the source of a relocated file may be any stock partition.
_PATH = r"(?:vendor|odm|system_ext|product|system)/[A-Za-z0-9_@+.,/-]+"
LINE = re.compile(rf"^({_PATH})(?::({_PATH}))?((?:;[A-Z_]+(?:=[A-Za-z0-9_@+.,/-]+)?)*)\|([0-9a-f]{{64}})$")
# The partitions this list installs to (product: the display device config of the panel).
INSTALLED = re.compile(r"^(vendor|odm|system_ext|product/etc/displayconfig)/")

FORBIDDEN = [
    # Xiaomi HAL services need the MIUI framework, except the vibrator HAL
    # (IVibrator/vibratorfeature), which serves the AOSP vibrator interface.
    r"/bin/hw/vendor\.xiaomi\.(?!hardware\.vibratorfeature\.service$)", r"soter", r"mlipay", r"wfd", r"perf-hal",
    # MIUI camera: the QuickCamera service needs the MIUI framework (MIUI_CAMERA below).
    r"quickcamera",
    # Dolby: only the sections of DOLBY below (MiSound needs the MIUI
    # framework; the 64-bit Codec2 and OMX copies have no user here).
    r"/libmisoundfx\.so$", r"^vendor/lib64/(c2\.dolby\.|libdolbyvision|libdolbyottcameracontrol|libstagefright_soft_|"
    r"libstagefrightdolby|libdeccfg)", r"/libswdap\.so$", r"^vendor/lib/soundfx/",
    r"^vendor/etc/vintf/", r"/init\.(qcom|target)\.rc$", r"/rfsa/adsp/libVpp", r"tracker_6dof",
    r"_(8250|8350)\.so$",
    # IR is our own AIDL HAL over the kernel's /dev/ir_spi (CONFIG_IR_SPI); no IR blob.
    r"consumerir", r"android\.hardware\.ir@",
    # AOSP libraries are built from the AOSP 17 sources, not copied from the OTA.
    r"/libcodec2_(vndk|hidl)", r"/libhidltransport\.so$",
]
# The stock Dolby components, by section; elsewhere "dolby" only names the
# mi_thermald configuration of its video scene (thermal-map.conf, scene 7).
DOLBY = {
    "Dolby Atmos (DAX3): Dolby media service and audio effects": {
        "vendor/bin/hw/vendor.dolby.hardware.dms@2.0-service", "vendor/etc/dolby/dax-default.xml",
        "vendor/etc/init/vendor.dolby.hardware.dms@2.0-service.rc", "vendor/lib64/libdapparamstorage.so",
        "vendor/lib64/libdlbdsservice.so", "vendor/lib64/soundfx/libhwdap.so",
        "vendor/lib64/soundfx/libswgamedap.so", "vendor/lib64/soundfx/libswvqe.so",
        "vendor/lib64/vendor.dolby.hardware.dms@2.0-impl.so", "vendor/lib64/vendor.dolby.hardware.dms@2.0.so"},
    "Dolby audio decoders: AC-3, E-AC-3, E-AC-3 JOC and AC-4 (OMX)": {
        "vendor/etc/media_codecs_dolby_audio.xml", "vendor/lib/libdeccfg.so",
        "vendor/lib/libstagefright_soft_ac4dec.so", "vendor/lib/libstagefright_soft_ddpdec.so",
        "vendor/lib/libstagefrightdolby.so", "vendor/lib/vendor.dolby.hardware.dms@2.0.so"},
    "Dolby Vision: Codec2 service and decoders": {
        "vendor/bin/hw/dolbycodec2", "vendor/etc/dolby_vision.cfg",
        "vendor/etc/init/vendor.dolby.media.c2@1.0-service.rc", "vendor/etc/media_codecs_with_dolby_taro.xml",
        "vendor/lib/c2.dolby.avc.dec.so", "vendor/lib/c2.dolby.avc.sec.dec.so", "vendor/lib/c2.dolby.client.so",
        "vendor/lib/c2.dolby.egl.so", "vendor/lib/c2.dolby.hevc.dec.so", "vendor/lib/c2.dolby.hevc.enc.so",
        "vendor/lib/c2.dolby.hevc.sec.dec.so", "vendor/lib/c2.dolby.store.so",
        "vendor/lib/libdolbyottcameracontrol.so", "vendor/lib/libdolbyvision.so"},
}
# The MIUI camera section: what it installs outside vendor and odm, as
# "<installed path>;<arguments>".
MIUI_CAMERA = "MIUI Camera: the HAL extension, the MIVI algorithm engine and the JNI libraries of the camera app"
# The app itself comes from another OTA (miuicamera/proprietary-files.txt, tests/test_camera_app.py).
MIUI_CAMERA_SYSTEM_EXT = {
    "system_ext/lib64/libcamera_algoup_jni.xiaomi.so;",
    "system_ext/lib64/libcamera_mianode_jni.xiaomi.so;",
    "system_ext/lib64/libmicampostproc_client.so;",
    "system_ext/lib64/vendor.xiaomi.hardware.campostproc@1.0.so;MODULE_SUFFIX=_system_ext",
}
# The five mondrian cameras: wide (two module vendors), front, ultra-wide, macro.
CAMERA_SENSORS = ["mondrian_aac_ov64b40_wide_ii", "mondrian_sunny_ov64b40_wide_i", "ov16a1q_front",
                  "ov08d10_ultra", "ov02b10_macro"]


def entries():
    rows, section, seen = [], None, set()
    for number, raw in enumerate(LIST.read_text().splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# === ") and line.endswith(" ==="):
            section = line[6:-4]
            continue
        if line.startswith("#"):
            continue
        match = LINE.match(line)
        assert match, f"line {number}: {raw!r}"
        assert section, f"line {number}: entry before the first section"
        path = match.group(2) or match.group(1)
        assert INSTALLED.match(path), f"line {number}: installs {path}"
        assert path not in seen, f"line {number}: duplicate {path}"
        seen.add(path)
        rows.append((section, path))
        ARGS[path] = match.group(3).lstrip(";")
    return rows


# The extract-utils arguments of each installed path.
ARGS = {}


def elf_soname(path):
    """DT_SONAME of an ELF shared library, or None (read from the dynamic segment)."""
    data = Path(path).read_bytes()
    if data[:4] != b"\x7fELF":
        return None
    wide, end = data[4] == 2, "<" if data[5] == 1 else ">"
    if wide:
        phoff, phentsize, phnum = struct.unpack_from(end + "Q", data, 0x20)[0], *struct.unpack_from(end + "HH", data, 0x36)
        ph, dyn = end + "IIQQQQQQ", end + "qQ"
    else:
        phoff, phentsize, phnum = struct.unpack_from(end + "I", data, 0x1C)[0], *struct.unpack_from(end + "HH", data, 0x2A)
        ph, dyn = end + "IIIIIIII", end + "iI"
    loads, dynamic = [], None
    for i in range(phnum):
        fields = struct.unpack_from(ph, data, phoff + i * phentsize)
        if wide:
            kind, offset, vaddr, filesz = fields[0], fields[2], fields[3], fields[5]
        else:
            kind, offset, vaddr, filesz = fields[0], fields[1], fields[2], fields[4]
        if kind == 1:
            loads.append((vaddr, offset, filesz))
        elif kind == 2:
            dynamic = (offset, filesz)
    if dynamic is None:
        return None
    tags, step = {}, struct.calcsize(dyn)
    for pos in range(dynamic[0], dynamic[0] + dynamic[1], step):
        tag, value = struct.unpack_from(dyn, data, pos)
        if tag == 0:
            break
        tags.setdefault(tag, value)
    if 14 not in tags or 5 not in tags:  # DT_SONAME, DT_STRTAB
        return None
    strtab = next(off + tags[5] - va for va, off, size in loads if va <= tags[5] < va + size)
    start = strtab + tags[14]
    return data[start:data.index(b"\0", start)].decode()


# PRODUCT_COPY_FILES keeps the first copy to a destination and drops the rest
# (build/make/core/Makefile, product_copy_files_ignored.txt), and the entries of
# an inherited makefile come where inherit-product is called: mondrian-vendor.mk,
# inherited at the top of device.mk, would win over the tree's own file.
_OUT = {"$(TARGET_COPY_OUT_VENDOR)": "vendor", "$(TARGET_COPY_OUT_ODM)": "odm",
        "$(TARGET_COPY_OUT_PRODUCT)": "product", "$(TARGET_COPY_OUT_SYSTEM_EXT)": "system_ext",
        "$(TARGET_COPY_OUT_SYSTEM)": "system"}


def copy_destinations(makefile):
    text = makefile.read_text().replace("\\\n", " ")
    found = set()
    for match in re.finditer(r"^\s*PRODUCT_COPY_FILES\s*[+:]?=(.*)$", text, re.M):
        for word in match.group(1).split():
            if word.startswith("#"):
                break
            if ":" in word:
                destination = word.split(":")[1]
                for macro, partition in _OUT.items():
                    destination = destination.replace(macro, partition)
                found.add(destination)
    return found


class MondrianProprietaryList(unittest.TestCase):
    rows = entries()
    paths = {path for _, path in rows}

    def test_sections_are_sorted_and_explained(self):
        sections = {}
        for section, path in self.rows:
            sections.setdefault(section, []).append(path)
        for section, paths in sections.items():
            with self.subTest(section=section):
                self.assertEqual(paths, sorted(paths))
        text = LIST.read_text()
        for header in re.findall(r"^# === (.+) ===$", text, re.M):
            following = text.split(f"# === {header} ===", 1)[1].lstrip("\n").splitlines()[0]
            self.assertTrue(following.startswith("# "), header)

    def test_files_of_the_tree_are_not_listed(self):
        tree = copy_destinations(ROOT / "device.mk")
        self.assertIn("vendor/etc/permissions/android.hardware.consumerir.xml", tree)
        camera = {line.split("|")[0].split(";")[0].split(":")[-1]
                  for line in (ROOT / "miuicamera/proprietary-files.txt").read_text().splitlines()
                  if line.strip() and not line.startswith("#")}
        self.assertEqual(sorted(tree & (self.paths | camera)), [])

    def test_no_excluded_component(self):
        for path in self.paths:
            with self.subTest(path=path):
                for pattern in FORBIDDEN:
                    self.assertIsNone(re.search(pattern, path), pattern)

    def test_dolby_is_the_stock_set(self):
        for section, expected in DOLBY.items():
            with self.subTest(section=section):
                self.assertEqual({p for s, p in self.rows if s == section}, expected)
        named = {p for _, p in self.rows if "dolby" in p.lower()}
        dolby_sections = {p for s, p in self.rows if s in DOLBY}
        self.assertEqual(named - dolby_sections, {"vendor/etc/thermal-dolbyvision.conf"})

    def test_miui_camera(self):
        section = {p for s, p in self.rows if s == MIUI_CAMERA}
        # system_ext holds only the MIUI Camera; product only the display config of the panel.
        outside = {f"{p};{ARGS[p]}" for p in self.paths if p.startswith("system_ext/")}
        self.assertEqual(outside, MIUI_CAMERA_SYSTEM_EXT)
        self.assertLessEqual({p.split(";")[0] for p in outside}, section)
        for required in ("vendor/lib64/hw/camera.xiaomi.so", "vendor/lib64/libmialgoengine.so",
                         "vendor/lib64/vendor.xiaomi.hardware.bgservice@1.0-impl.so",
                         "vendor/lib64/vendor.xiaomi.hardware.campostproc@1.0-service-impl.so"):
            self.assertIn(required, section)
        self.assertGreaterEqual(sum("/camera/plugins/com.xiaomi.plugin." in p for p in section), 20)
        shipped = set(self.paths)
        common = next((d / "proprietary-files.txt" for d in (ROOT.parent / "android_device_xiaomi_sm8450-common",
                                                              ROOT.parent / "sm8450-common") if d.is_dir()), None)
        if common:  # the Qualcomm libraries (libOpenCL, libcdsprpc, libSNPE) come from the common list
            shipped |= {line.split("|")[0].split(";")[0] for line in common.read_text().splitlines()
                        if line and not line.startswith("#")}
        # The vendor libraries the app may load (miuicamera/public.libraries.txt) are shipped.
        public = [line.split()[0] for line in (ROOT / "miuicamera/public.libraries.txt").read_text().splitlines()
                  if line.strip() and not line.startswith("#")]
        self.assertTrue(public)
        for lib in public:
            if common or lib.startswith(("libmi", "libxmi")):
                self.assertTrue({f"vendor/lib64/{lib}", f"odm/lib64/{lib}"} & shipped, lib)
        # The provider loads camera.xiaomi.so (hw_get_module "camera", ro.hardware.camera).
        self.assertRegex((ROOT / "vendor.prop").read_text(), r"(?m)^ro\.hardware\.camera=xiaomi$")

    def test_device_hardware_is_covered(self):
        for sensor in CAMERA_SENSORS:
            self.assertTrue(any("com.qti.sensor." in p and sensor in p for p in self.paths), sensor)
        for required in ("vendor/bin/hw/vendor.qti.camera.provider@2.7-service_64",
                         "vendor/lib64/hw/camera.qcom.so", "vendor/firmware/CAMERA_ICP.mdt",
                         "vendor/firmware/goodix_firmware_m11a.bin", "vendor/firmware/goodix_cfg_group_m11a.bin",
                         "vendor/firmware/aw882xx_acf.bin", "vendor/bin/hw/mfp-daemon",
                         "odm/lib64/vendor.xiaomi.hardware.fx.tunnel@1.0.so"):
            self.assertIn(required, self.paths)

    def test_soname_matches_the_installed_name(self):
        # Soong's check_elf_files refuses a prebuilt whose DT_SONAME is not its file name. A stock
        # library loaded only with dlopen() by its file name (libalNN_snpe.so keeps the SONAME
        # libalNN.so) is listed with DISABLE_CHECKELF so that the blob stays as stock.
        stock = os.environ.get("MONDRIAN_STOCK_FS")
        if not stock:
            self.skipTest("needs MONDRIAN_STOCK_FS (the extracted stock OS3.0.8.0)")
        sources = {}
        for raw in LIST.read_text().splitlines():
            match = LINE.match(raw.strip())
            if match:
                sources[match.group(2) or match.group(1)] = match.group(1)
        checked = 0
        for path, source in sorted(sources.items()):
            # extract-utils writes prebuilt_rfsa (DSP) and kernel module rules for these, not cc_prebuilt.
            if not re.search(r"/lib(64)?/.+\.so$", path) or re.search(r"/lib/(rfsa|modules)/", path):
                continue
            soname = elf_soname(Path(stock) / source)
            checked += 1
            with self.subTest(path=path):
                if soname not in (None, path.rsplit("/", 1)[1]):
                    self.assertTrue({"DISABLE_CHECKELF", "FIX_SONAME"} & set(ARGS[path].split(";")),
                                    f"SONAME {soname}")
        self.assertGreater(checked, 300)
        self.assertEqual(elf_soname(Path(stock) / "vendor/lib64/libalNN_snpe.so"), "libalNN.so")
        self.assertEqual(ARGS["vendor/lib64/libalNN_snpe.so"], "DISABLE_CHECKELF")

    def test_header_states_provenance_and_no_redistribution(self):
        head = LIST.read_text().split("# ===", 1)[0]
        self.assertIn("OS3.0.8.0.VMNCNXM", head)
        self.assertIn("ota-source.json", head)
        self.assertIn("not redistributed", head)


if __name__ == "__main__":
    unittest.main()
