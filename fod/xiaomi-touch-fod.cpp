/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 *
 * Turns on Touch_Fod_Enable (mode 10) of /dev/xiaomi-touch. With it the touch
 * driver reports a finger on the sensor in /sys/class/touch/touch_dev/
 * fod_press_status, which mfp-daemon watches. On MIUI the stock touchfeature
 * HAL does this for mfp-daemon with ioctl(0x5400, {id, mode, value}); that HAL
 * stays out of this tree. Checked on a device: without the mode the node stays
 * 0, with it each press shows up, also with the screen off.
 */

#include <fcntl.h>
#include <sys/ioctl.h>

#include <android-base/logging.h>
#include <android-base/unique_fd.h>

namespace {
constexpr const char* kTouchDevice = "/dev/xiaomi-touch";
constexpr unsigned long kSetCurValue = _IO('T', 0);  // 0x5400
constexpr int kTouchId = 0;
constexpr int kTouchFodEnable = 10;
}  // namespace

int main() {
    android::base::InitLogging(nullptr, android::base::KernelLogger);
    android::base::unique_fd fd(open(kTouchDevice, O_RDWR | O_CLOEXEC));
    if (fd < 0) {
        PLOG(ERROR) << "open " << kTouchDevice;
        return 1;
    }
    int request[8] = {kTouchId, kTouchFodEnable, 1};
    if (ioctl(fd.get(), kSetCurValue, request) < 0) {
        PLOG(ERROR) << "Touch_Fod_Enable";
        return 1;
    }
    LOG(INFO) << "Touch_Fod_Enable on";
    return 0;
}
