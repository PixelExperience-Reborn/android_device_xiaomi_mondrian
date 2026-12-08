/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <memory>
#include <mutex>

#include <aidl/android/hardware/biometrics/fingerprint/BnFingerprint.h>
#include <thread/WorkerThread.h>

#include "FodTouch.h"
#include "MfpDaemon.h"
#include "Session.h"

namespace aidl::android::hardware::biometrics::fingerprint {

// The fingerprint HAL of mondrian: the Goodix optical sensor under the display, served by the
// stock mfp-daemon. The framework of Android 17 only takes AIDL fingerprint HALs; this one
// describes the sensor to it (type, place and size on the panel) and drives the daemon.
class Fingerprint : public BnFingerprint {
  public:
    Fingerprint();

    ndk::ScopedAStatus getSensorProps(std::vector<SensorProps>* out) override;
    ndk::ScopedAStatus createSession(int32_t sensorId, int32_t userId,
                                     const std::shared_ptr<ISessionCallback>& cb,
                                     std::shared_ptr<ISession>* out) override;

  private:
    const std::shared_ptr<MfpDaemon> mDaemon;
    const std::shared_ptr<FodTouch> mFodTouch;
    WorkerThread mWorker;

    std::mutex mLock;
    std::shared_ptr<Session> mSession;
};

}  // namespace aidl::android::hardware::biometrics::fingerprint
