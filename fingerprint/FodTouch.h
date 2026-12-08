/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <mutex>
#include <optional>

namespace aidl::android::hardware::biometrics::fingerprint {

// The fingerprint-on-display mode of the touch driver (Touch_Fod_Enable of goodix_core). Only
// with it on does the driver report a finger on the sensor in
// /sys/class/touch/touch_dev/fod_press_status, which the FodEngine of mfp-daemon and the UDFPS
// sensor of this tree (sensors/) watch, and it does so also with the panel off. On HyperOS
// mfp-daemon sets it through the touchfeature HAL, which this tree leaves out; the HAL sets it
// here with the same ioctl.
class FodTouch {
  public:
    // Applies the mode when it differs from the last one applied.
    void set(bool enabled);

  private:
    std::mutex mLock;
    std::optional<bool> mApplied;
};

}  // namespace aidl::android::hardware::biometrics::fingerprint
