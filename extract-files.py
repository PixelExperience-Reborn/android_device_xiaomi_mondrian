#!/usr/bin/env -S PYTHONPATH=../../../tools/extract-utils python3
#
# SPDX-FileCopyrightText: PixelExperience-Reborn
# SPDX-License-Identifier: Apache-2.0
#
# Build rules for the proprietary files of mondrian (camera, sensors,
# audio calibration, DSP modules). The files are reproduced from the
# official OTA by device/xiaomi/sm8450-common/tools/extract_proprietary.py.

from extract_utils.fixups_lib import (
    lib_fixups,
    lib_fixups_user_type,
    libs_proto_3_9_1,
)
from extract_utils.main import (
    ExtractUtils,
    ExtractUtilsModule,
)

namespace_imports = [
    'device/xiaomi/mondrian',
    # libprocessgroup_shim of the camera blobs (tools/blob_fixups.py).
    'device/xiaomi/sm8450-common',
    'vendor/xiaomi/sm8450-common',
]

def lib_fixup_vendor_suffix(lib: str, partition: str, *args, **kwargs):
    return f'{lib}_{partition}' if partition == 'vendor' else None


def lib_fixup_system_ext_suffix(lib: str, partition: str, *args, **kwargs):
    return f'{lib}_{partition}' if partition == 'system_ext' else None


# Vendor copies of libraries that Android 17 builds for system only: the
# blob keeps its file name (MODULE_SUFFIX=_vendor in the list) and its
# users depend on the suffixed module.
lib_fixups: lib_fixups_user_type = {
    # The stock libprotobuf-cpp-{lite,full}-3.9.1 ship in the lists, so the
    # blobs link them as they are instead of a -vendorcompat module.
    **{k: v for k, v in lib_fixups.items() if k != libs_proto_3_9_1},
    (
        'libkeymaster_messages',
    ): lib_fixup_vendor_suffix,
    # The HyperOS camera app's interface library ships in vendor and in
    # system_ext, as stock: the system_ext copy is listed with
    # MODULE_SUFFIX=_system_ext and its users there depend on that module.
    (
        'vendor.xiaomi.hardware.campostproc@1.0',
    ): lib_fixup_system_ext_suffix,
}

module = ExtractUtilsModule(
    'mondrian',
    'xiaomi',
    lib_fixups=lib_fixups,
    namespace_imports=namespace_imports,
)

if __name__ == '__main__':
    utils = ExtractUtils.device_with_common(module, 'sm8450-common', module.vendor)
    utils.run()
