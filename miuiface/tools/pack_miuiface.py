#!/usr/bin/env python3
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0

"""Add the miui.* compat classes to the HyperOS face engine (com.miui.face).

The APK comes from the official OTA OS3.0.8.0.VMNCNXM, pinned by SHA-256
(miuiface/proprietary-files.txt); nothing of it is in git. Soong runs this tool
from a genrule with the declared google-smali assembler: no downloads, no
source tree writes, no resource rebuild, and the engine's own DEX is not
touched.

The engine reads a few members of the HyperOS framework classes miui.os.Build
and miui.util.FeatureParser, which an Android 17 build does not have. This
tool assembles the compat smali of miuiface/compat into classes2.dex (google-
smali, the DEX version of the engine's classes.dex), checks that it defines
every miui.* class, field and method that classes.dex references and nothing
that classes.dex defines itself, and writes the APK with classes2.dex next to
classes.dex. Every other entry is copied unchanged (the native libraries stay
stored, as extractNativeLibs="false" needs); the signature goes, and Soong
signs the result with the platform certificate, which also page-aligns the
libraries.
"""

import argparse
import copy
import hashlib
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

# google-smali selects the bytecode format from --api: API 28 writes DEX 039.
DEX_APIS = {35: 23, 37: 25, 38: 27, 39: 28}
DEX_NAME = re.compile(r"classes(?:[2-9]|[1-9][0-9]+)?\.dex")
CLASS_LINE = re.compile(r"^\.class\b[^\n]*?\s(L[^;\s]+;)\s*$", re.M)
# The framework packages the compat classes stand in for.
COMPAT_PREFIX = "Lmiui/"
ACC_STATIC = 0x8


class PackError(ValueError):
    pass


def validate_dex(data, name, expected_version=None):
    """Check the standalone DEX envelope (as patch_miuicamera.py does)."""
    if len(data) < 112:
        raise PackError(f"{name}: truncated DEX header")
    magic = re.fullmatch(rb"dex\n([0-9]{3})\x00", data[:8])
    if magic is None:
        raise PackError(f"{name}: invalid DEX magic")
    version = int(magic[1])
    file_size, header_size, endian = struct.unpack_from("<III", data, 32)
    if version not in DEX_APIS:
        raise PackError(f"{name}: unsupported DEX version {version:03d}")
    if header_size != 112:
        raise PackError(f"{name}: DEX {version:03d} header size is {header_size}, expected 112")
    if expected_version is not None and version != expected_version:
        raise PackError(f"{name}: DEX version {version:03d}, expected {expected_version:03d}")
    if file_size != len(data):
        raise PackError(f"{name}: DEX file size does not match its header")
    if endian != 0x12345678:
        raise PackError(f"{name}: unsupported DEX byte order")
    if hashlib.sha1(data[32:]).digest() != data[12:32]:
        raise PackError(f"{name}: DEX SHA-1 mismatch")
    if zlib.adler32(data[12:]) != struct.unpack_from("<I", data, 8)[0]:
        raise PackError(f"{name}: DEX Adler-32 mismatch")
    return version


def _uleb128(data, pos):
    value = shift = 0
    while True:
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, pos
        shift += 7
        if shift > 28:
            raise PackError("invalid ULEB128 in DEX")


class Dex:
    """The classes, members and member references of one DEX file."""

    def __init__(self, data, name):
        self.name = name
        try:
            self._parse(data)
        except (struct.error, IndexError) as error:
            raise PackError(f"{name}: malformed DEX ({error})") from None

    def _parse(self, data):
        (strings_n, strings_off, types_n, types_off, protos_n, protos_off, fields_n, fields_off,
         methods_n, methods_off, classes_n, classes_off) = struct.unpack_from("<12I", data, 0x38)

        def string(index):
            pos = struct.unpack_from("<I", data, strings_off + 4 * index)[0]
            _, pos = _uleb128(data, pos)
            end = data.index(b"\0", pos)
            return data[pos:end].decode("utf-8", "surrogateescape")

        descriptors = [string(struct.unpack_from("<I", data, types_off + 4 * i)[0]) for i in range(types_n)]
        protos = []
        for i in range(protos_n):
            _, return_type, params_off = struct.unpack_from("<III", data, protos_off + 12 * i)
            params = []
            if params_off:
                count = struct.unpack_from("<I", data, params_off)[0]
                params = [descriptors[t] for t in struct.unpack_from(f"<{count}H", data, params_off + 4)]
            protos.append("(" + "".join(params) + ")" + descriptors[return_type])
        self.types = set(descriptors)
        self.field_refs = []
        for i in range(fields_n):
            owner, kind, name = struct.unpack_from("<HHI", data, fields_off + 8 * i)
            self.field_refs.append((descriptors[owner], string(name), descriptors[kind]))
        self.method_refs = []
        for i in range(methods_n):
            owner, proto, name = struct.unpack_from("<HHI", data, methods_off + 8 * i)
            self.method_refs.append((descriptors[owner], string(name), protos[proto]))
        self.classes, self.fields, self.methods = set(), {}, {}
        for i in range(classes_n):
            class_idx, *_, data_off, _ = struct.unpack_from("<8I", data, classes_off + 32 * i)
            self.classes.add(descriptors[class_idx])
            if not data_off:
                continue
            sizes = []
            pos = data_off
            for _ in range(4):
                size, pos = _uleb128(data, pos)
                sizes.append(size)
            for count, refs, table, is_method in ((sizes[0], self.field_refs, self.fields, False),
                                                  (sizes[1], self.field_refs, self.fields, False),
                                                  (sizes[2], self.method_refs, self.methods, True),
                                                  (sizes[3], self.method_refs, self.methods, True)):
                index = 0
                for _ in range(count):
                    diff, pos = _uleb128(data, pos)
                    flags, pos = _uleb128(data, pos)
                    if is_method:
                        _, pos = _uleb128(data, pos)  # code_off
                    index += diff
                    table[refs[index]] = flags


def check_compat(engine, compat):
    """The compat DEX defines what the engine needs from miui.* and nothing of its own."""
    clashes = sorted(engine.classes & compat.classes)
    if clashes:
        raise PackError("the compat classes would replace classes of the engine: " + ", ".join(clashes))
    foreign = sorted(c for c in compat.classes if not c.startswith(COMPAT_PREFIX))
    if foreign:
        raise PackError("compat classes outside miui.*: " + ", ".join(foreign))
    missing = sorted(t for t in engine.types
                     if t.startswith(COMPAT_PREFIX) and t not in engine.classes and t not in compat.classes)
    for owner, name, kind in engine.field_refs:
        if owner.startswith(COMPAT_PREFIX) and owner not in engine.classes:
            flags = compat.fields.get((owner, name, kind))
            if flags is None:
                missing.append(f"{owner}->{name}:{kind}")
            elif not flags & ACC_STATIC:
                raise PackError(f"{owner}->{name} must be static, as on HyperOS")
    for owner, name, proto in engine.method_refs:
        if owner.startswith(COMPAT_PREFIX) and owner not in engine.classes:
            if (owner, name, proto) not in compat.methods:
                missing.append(f"{owner}->{name}{proto}")
    if missing:
        raise PackError("the compat classes do not define: " + ", ".join(missing))


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_signature(name):
    upper = name.upper()
    return upper.startswith("META-INF/") and (
        upper.endswith((".SF", ".RSA", ".DSA", ".EC")) or upper == "META-INF/MANIFEST.MF")


def stage_smali(sources, directory):
    """Copy the smali files to directory, one per class, named after the class."""
    seen = set()
    for source in sources:
        text = Path(source).read_text(encoding="utf-8")
        match = CLASS_LINE.search(text)
        if match is None:
            raise PackError(f"{source}: no .class line")
        descriptor = match[1]
        if descriptor in seen:
            raise PackError(f"{source}: {descriptor} is defined twice")
        seen.add(descriptor)
        target = directory.joinpath(*descriptor[1:-1].split("/")).with_suffix(".smali")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    if not seen:
        raise PackError("no compat smali files")


def write_apk(source, destination, dex):
    """The input entries with classes2.dex after classes.dex, without the signature."""
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(destination, "w") as dst:
        for info in src.infolist():
            if is_signature(info.filename):
                continue
            with src.open(info) as reader, dst.open(copy.copy(info), "w") as writer:
                shutil.copyfileobj(reader, writer)
            if info.filename == "classes.dex":
                entry = zipfile.ZipInfo("classes2.dex", date_time=info.date_time)
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = info.external_attr
                entry.create_system = info.create_system
                dst.writestr(entry, dex)


def build_apk(input_apk, output_apk, compat_smali, smali, work_dir, expected_sha256=None):
    if input_apk.resolve() == output_apk.resolve():
        raise PackError("the input APK must not be overwritten")
    if expected_sha256 and sha256_file(input_apk) != expected_sha256:
        raise PackError(f"{input_apk} is not the pinned face engine APK (SHA-256 {expected_sha256})")
    with zipfile.ZipFile(input_apk) as apk:
        names = apk.namelist()
        if len(names) != len(set(names)):
            raise PackError("the APK has duplicate ZIP entries")
        dex_names = [n for n in names if DEX_NAME.fullmatch(n)]
        if dex_names != ["classes.dex"]:
            raise PackError(f"expected the engine's single classes.dex, found {dex_names}")
        unstored = [i.filename for i in apk.infolist()
                    if i.filename.startswith("lib/") and i.compress_type != zipfile.ZIP_STORED]
        if unstored:
            raise PackError("compressed native libraries: " + ", ".join(unstored))
        engine_bytes = apk.read("classes.dex")
    version = validate_dex(engine_bytes, "classes.dex")
    engine = Dex(engine_bytes, "classes.dex")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_apk.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="miuiface-", dir=work_dir) as temp:
        root = Path(temp)
        stage_smali(compat_smali, root / "smali")
        rebuilt = root / "classes2.dex"
        # One job: serial interning keeps the DEX pools in a reproducible order.
        subprocess.run([smali, "assemble", "--api", str(DEX_APIS[version]), "--jobs", "1",
                        "--output", str(rebuilt), str(root / "smali")], check=True)
        compat_bytes = rebuilt.read_bytes()
        validate_dex(compat_bytes, "classes2.dex", version)
        check_compat(engine, Dex(compat_bytes, "classes2.dex"))
        temporary_apk = root / "MiuiFace.apk"
        write_apk(input_apk, temporary_apk, compat_bytes)
        with zipfile.ZipFile(temporary_apk) as check:
            if check.testzip() is not None:
                raise PackError("the rebuilt APK failed ZIP verification")
            if [n for n in check.namelist() if DEX_NAME.fullmatch(n)] != ["classes.dex", "classes2.dex"]:
                raise PackError("the rebuilt APK does not hold classes.dex and classes2.dex")
            if check.read("classes.dex") != engine_bytes or check.read("classes2.dex") != compat_bytes:
                raise PackError("the rebuilt APK changed a DEX file")
        os.replace(temporary_apk, output_apk)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True, help="the pinned face engine APK")
    parser.add_argument("--output", type=Path, required=True, help="the unsigned APK with classes2.dex")
    parser.add_argument("--smali", required=True, help="google-smali smali (android-smali)")
    parser.add_argument("--work-dir", type=Path, required=True, help="scratch directory")
    parser.add_argument("--expect-sha256", help="refuse any other input APK")
    parser.add_argument("compat", type=Path, nargs="+", help="the compat smali files")
    args = parser.parse_args()
    try:
        build_apk(args.input, args.output, args.compat, args.smali, args.work_dir, args.expect_sha256)
    except (PackError, OSError, KeyError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"MiuiFace pack: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
