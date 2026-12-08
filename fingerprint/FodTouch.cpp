/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include "FodTouch.h"

#include <fcntl.h>
#include <sys/ioctl.h>

#include <cstdint>

#include <android-base/logging.h>
#include <android-base/unique_fd.h>

namespace aidl::android::hardware::biometrics::fingerprint {

namespace {

// Character device of xiaomi_touch.ko (system 0664, rootdir/etc/init/touch_report.rc).
constexpr char kTouchDevice[] = "/dev/xiaomi-touch";

// xiaomi_touch_dev_ioctl: command number 0 (SET_CUR_VALUE) of type 'T', argument
// {touch id, mode, value}. The driver copies 1024 bytes from the argument whatever the command,
// so the buffer has that size. The stock touchfeature HAL makes the same call for mfp-daemon.
constexpr unsigned long kSetCurValue = _IO('T', 0);
constexpr size_t kIoctlBufferWords = 1024 / sizeof(int32_t);
constexpr int32_t kTouchId = 0;
constexpr int32_t kTouchFodEnable = 10;

}  // namespace

void FodTouch::set(bool enabled) {
    std::lock_guard lock(mLock);
    if (mApplied == enabled) return;

    ::android::base::unique_fd fd(open(kTouchDevice, O_RDWR | O_CLOEXEC));
    if (fd < 0) {
        PLOG(ERROR) << "open " << kTouchDevice;
        return;
    }
    int32_t request[kIoctlBufferWords] = {kTouchId, kTouchFodEnable, enabled ? 1 : 0};
    if (ioctl(fd.get(), kSetCurValue, request) < 0) {
        PLOG(ERROR) << "Touch_Fod_Enable " << enabled;
        return;
    }
    mApplied = enabled;
    LOG(INFO) << "Touch_Fod_Enable " << (enabled ? "on" : "off");
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
