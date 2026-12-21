#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 The LineageOS Project
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0

"""Apply the smali patches to the Xiaomi 12 (cupid) MIUI Camera 5.3.001510.1.

The APK comes from the official OTA OS2.0.209.0.VLCMIXM, pinned by SHA-256
(miuicamera/proprietary-files.txt); nothing of it is in git. Soong runs this
tool from a genrule with the declared google-smali host tools: no downloads,
no source tree writes, no apktool resource rebuild.

It disassembles the DEX files the patches touch (google-smali baksmali,
--use-locals --sequential-labels), applies every hunk of every patch by exact
context (no line numbers, no fuzz, each context unique), reassembles them with
the input's DEX version, validates the DEX headers and checksums, and copies
every other ZIP entry unchanged. The signature and the ART baseline profiles go
(they describe the original DEX); Soong signs the result with the platform
certificate.
"""

import argparse
import copy
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
SMALI_ROOT = re.compile(r"smali(?:_classes([2-9]|[1-9][0-9]+))?")
PROFILES = {"assets/dexopt/baseline.prof", "assets/dexopt/baseline.profm"}
# Select the bytecode format from the prebuilt, not the ROM's Android API.
# google-smali maps API 35 to DEX 041 but still writes a 112-byte header, which
# ART rejects for 041; API 28 emits the input's DEX 039. The target SDK of the
# APK does not change.
DEX_APIS = {35: 23, 37: 25, 38: 27, 39: 28, 40: 34}
DEX_NAME = re.compile(r"classes(?:[2-9]|[1-9][0-9]+)?\.dex")


class PatchError(ValueError):
    pass


def dex_for(target):
    """classes<N>.dex of a smali path (smali/... or smali_classes<N>/...)."""
    match = SMALI_ROOT.fullmatch(PurePosixPath(target).parts[0])
    if match is None or len(PurePosixPath(target).parts) < 2 or not target.endswith(".smali"):
        raise PatchError(f"not a smali file of the APK: {target}")
    return f"classes{match[1] or ''}.dex"


def validate_dex(data, name, expected_version=None):
    """Check the standalone DEX envelope before ART sees the generated APK.

    A format and integrity guard, not a bytecode verifier. DEX 041 containers
    need another writer and are refused.
    """
    if len(data) < 112:
        raise PatchError(f"{name}: truncated DEX header")
    magic = re.fullmatch(rb"dex\n([0-9]{3})\x00", data[:8])
    if magic is None:
        raise PatchError(f"{name}: invalid DEX magic")
    version = int(magic[1])
    file_size, header_size, endian = struct.unpack_from("<III", data, 32)
    required_header = 120 if version >= 41 else 112
    if header_size != required_header:
        raise PatchError(f"{name}: DEX {version:03d} header size is {header_size}, expected {required_header}")
    if version not in DEX_APIS:
        raise PatchError(f"{name}: unsupported DEX version {version:03d}")
    if expected_version is not None and version != expected_version:
        raise PatchError(f"{name}: DEX version changed from {expected_version:03d} to {version:03d}")
    if file_size != len(data):
        raise PatchError(f"{name}: DEX file size does not match its header")
    if endian != 0x12345678:
        raise PatchError(f"{name}: unsupported DEX byte order")
    if hashlib.sha1(data[32:]).digest() != data[12:32]:
        raise PatchError(f"{name}: DEX SHA-1 mismatch")
    if zlib.adler32(data[12:]) != struct.unpack_from("<I", data, 8)[0]:
        raise PatchError(f"{name}: DEX Adler-32 mismatch")
    return version


def validate_apk_dex(apk, expected_versions=None):
    versions = {}
    for name in apk.namelist():
        if DEX_NAME.fullmatch(name):
            if name in versions:
                raise PatchError(f"duplicate DEX entry: {name}")
            expected = None if expected_versions is None else expected_versions.get(name)
            versions[name] = validate_dex(apk.read(name), name, expected)
    if expected_versions is not None and versions != expected_versions:
        raise PatchError("the rebuilt APK changed its DEX entries or versions")
    return versions


def parse_patch(text, origin):
    """[(smali path, [(before, after), ...]), ...] of a unified diff, in order."""
    lines = text.splitlines(keepends=True)
    files, target, i = [], None, 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("--- a/"):
            old = line[len("--- a/"):].rstrip("\n")
            i += 1
            if i >= len(lines) or lines[i] != "+++ b/" + old + "\n":
                raise PatchError(f"{origin}: a patch must modify {old} in place")
            dex_for(old)
            target = (old, [])
            files.append(target)
        elif line.startswith("--- ") or line.startswith("+++ "):
            raise PatchError(f"{origin}: only in-place changes of existing smali files are supported")
        elif line.startswith("@@"):
            match = HUNK.match(line)
            if target is None or match is None:
                raise PatchError(f"{origin}: invalid hunk header")
            old_count = int(match[2]) if match[2] is not None else 1
            new_count = int(match[4]) if match[4] is not None else 1
            old_lines, new_lines = [], []
            i += 1
            while len(old_lines) < old_count or len(new_lines) < new_count:
                if i >= len(lines):
                    raise PatchError(f"{origin}: truncated hunk")
                item = lines[i]
                if item == "\n":  # git also writes empty context lines without the space
                    item = " \n"
                if item[:1] not in (" ", "-", "+"):
                    raise PatchError(f"{origin}: invalid hunk line {item!r}")
                if item[0] in (" ", "-"):
                    old_lines.append(item[1:])
                if item[0] in (" ", "+"):
                    new_lines.append(item[1:])
                i += 1
            if len(old_lines) != old_count or len(new_lines) != new_count:
                raise PatchError(f"{origin}: hunk length mismatch")
            if not old_lines or not new_lines:
                raise PatchError(f"{origin}: hunks need context")
            target[1].append(("".join(old_lines), "".join(new_lines)))
            continue
        i += 1
    if not files or any(not hunks for _, hunks in files):
        raise PatchError(f"{origin}: no hunks")
    return files


def replace_hunks(text, hunks, origin):
    # Line numbers are ignored; the context must occur exactly once.
    for number, (before, after) in enumerate(hunks, 1):
        count = text.count(before)
        if count != 1:
            raise PatchError(f"{origin}: hunk {number} matches {count} times; "
                             "this is not the camera build the patches were made for")
        text = text.replace(before, after, 1)
    return text


def is_signature(name):
    upper = name.upper()
    return upper.startswith("META-INF/") and (
        upper.endswith((".SF", ".RSA", ".DSA", ".EC")) or upper == "META-INF/MANIFEST.MF")


def write_apk(source, destination, replacements):
    """Copy every entry (metadata and compression kept) but the signature and profiles."""
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(destination, "w") as dst:
        names = src.namelist()
        if len(names) != len(set(names)):
            raise PatchError("the APK has duplicate ZIP entries")
        for info in src.infolist():
            if is_signature(info.filename) or info.filename in PROFILES:
                continue
            metadata = copy.copy(info)
            if info.filename in replacements:
                dst.writestr(metadata, replacements[info.filename].read_bytes())
            else:
                with src.open(info) as reader, dst.open(metadata, "w") as writer:
                    shutil.copyfileobj(reader, writer)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_input(path, expected):
    if expected and sha256_file(path) != expected:
        raise PatchError(f"{path} is not the pinned camera APK (SHA-256 {expected})")


def build_apk(input_apk, output_apk, patches, baksmali, smali, work_dir, expected_sha256=None):
    if input_apk.resolve() == output_apk.resolve():
        raise PatchError("the input APK must not be overwritten")
    check_input(input_apk, expected_sha256)
    # Patches apply in file name order; later ones see the result of earlier ones.
    parsed = [(p.name, parse_patch(p.read_text(encoding="utf-8"), p.name))
              for p in sorted(patches, key=lambda p: p.name)]
    roots = sorted({PurePosixPath(t).parts[0] for _, files in parsed for t, _ in files})
    work_dir.mkdir(parents=True, exist_ok=True)
    output_apk.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="miuicamera-", dir=work_dir) as temp:
        root = Path(temp)
        with zipfile.ZipFile(input_apk) as src:
            versions = validate_apk_dex(src)
            for directory in roots:
                dex = dex_for(directory + "/x.smali")
                if dex not in versions:
                    raise PatchError(f"the APK has no {dex}")
                (root / dex).write_bytes(src.read(dex))
                subprocess.run([
                    baksmali, "-JXmx2g", "disassemble", "--api", str(DEX_APIS[versions[dex]]),
                    "--use-locals", "--sequential-labels", "--jobs", "4",
                    "--output", str(root / directory), str(root / dex),
                ], check=True)
        for origin, files in parsed:
            for target, hunks in files:
                path = root.joinpath(*PurePosixPath(target).parts)
                if not path.is_file():
                    raise PatchError(f"{origin}: {target} is not in the APK")
                path.write_text(replace_hunks(path.read_text(encoding="utf-8"), hunks,
                                              f"{origin} ({target})"), encoding="utf-8")
        replacements = {}
        for directory in roots:
            dex = dex_for(directory + "/x.smali")
            rebuilt = root / ("patched-" + dex)
            # One job: serial interning keeps the DEX pools in a reproducible order.
            subprocess.run([
                smali, "-JXmx2g", "assemble", "--api", str(DEX_APIS[versions[dex]]), "--jobs", "1",
                "--output", str(rebuilt), str(root / directory),
            ], check=True)
            validate_dex(rebuilt.read_bytes(), dex, versions[dex])
            replacements[dex] = rebuilt
        temporary_apk = root / "MiuiCamera.apk"
        write_apk(input_apk, temporary_apk, replacements)
        with zipfile.ZipFile(temporary_apk) as check:
            if check.testzip() is not None:
                raise PatchError("the rebuilt APK failed ZIP verification")
            validate_apk_dex(check, versions)
        os.replace(temporary_apk, output_apk)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--input", type=Path, required=True, help="the pinned camera APK")
    parser.add_argument("--output", type=Path, required=True, help="the patched, unsigned APK")
    parser.add_argument("--baksmali", required=True, help="google-smali baksmali (smali-baksmali)")
    parser.add_argument("--smali", required=True, help="google-smali smali (android-smali)")
    parser.add_argument("--work-dir", type=Path, required=True, help="scratch directory")
    parser.add_argument("--expect-sha256", help="refuse any other input APK")
    parser.add_argument("patches", type=Path, nargs="+", help="smali patches, applied in file name order")
    args = parser.parse_args()
    try:
        build_apk(args.input, args.output, args.patches, args.baksmali, args.smali,
                  args.work_dir, args.expect_sha256)
    except (PatchError, OSError, KeyError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        parser.exit(1, f"MiuiCamera patch: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
