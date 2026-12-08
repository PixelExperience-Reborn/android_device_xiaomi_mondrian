/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <cstdint>
#include <memory>
#include <mutex>
#include <vector>

#include <android/hardware/biometrics/fingerprint/2.1/IBiometricsFingerprint.h>
#include <hidl/HidlSupport.h>
#include <hwbinder/IBinder.h>

namespace aidl::android::hardware::biometrics::fingerprint {

using IMfpFingerprint = ::android::hardware::biometrics::fingerprint::V2_1::IBiometricsFingerprint;

// Commands of vendor.xiaomi.hardware.fingerprintextension@1.0::IXiaomiFingerprint::extCmd that
// the FodEngine of the stock mfp-daemon acts on. On HyperOS miui-services sends them; here the
// HAL does.
namespace ext {
constexpr int32_t kFingerprintState = 4;

// Values of kFingerprintState. With ro.hardware.fp.fod.touch.ctl.version=2.0 the FodEngine of
// the daemon lights the local high brightness mode of the panel when a finger lands on the
// sensor, but only in one of the *_START states; in any other state it logs "skip enable lhbm
// as fingerprint is idle" and captures nothing.
constexpr int32_t kEnrollStart = 1;
constexpr int32_t kEnrollStop = 2;
constexpr int32_t kAuthStart = 3;
constexpr int32_t kAuthStop = 4;
}  // namespace ext

// The client of the stock Goodix daemon (mfp-daemon): fingerprint HIDL 2.1 and the Xiaomi
// extension. The daemon is restarted by init when it dies; the next get() connects again and
// reports it through the generation, so that the session sets its active group again.
class MfpDaemon {
  public:
    class Listener {
      public:
        virtual ~Listener() = default;
        virtual void onEnrollResult(uint32_t fid, uint32_t remaining) = 0;
        virtual void onAcquired(int32_t info, int32_t vendorCode) = 0;
        virtual void onAuthenticated(uint32_t fid, const std::vector<uint8_t>& token) = 0;
        virtual void onError(int32_t error, int32_t vendorCode) = 0;
        virtual void onRemoved(uint32_t fid, uint32_t remaining) = 0;
        virtual void onEnumerate(uint32_t fid, uint32_t remaining) = 0;
        virtual void onDaemonDied() = 0;
    };

    MfpDaemon();
    ~MfpDaemon();

    // The HIDL service with this HAL's callback set, waiting for the daemon to register if it
    // is not up yet. nullptr if the daemon refused the callback. *generation changes each time
    // a new daemon instance was connected.
    ::android::sp<IMfpFingerprint> get(uint64_t* generation);

    // The connected HIDL service, nullptr if there is none (no waiting).
    ::android::sp<IMfpFingerprint> current();

    // Only one listener (the open session) gets the callbacks of the daemon.
    void setListener(std::weak_ptr<Listener> listener);

    // IXiaomiFingerprint::extCmd(cmd, param) on the connected daemon. Returns the result of the
    // daemon, or a negative errno if the call could not be made (-ENODEV: not connected).
    int32_t extCmd(int32_t cmd, int32_t param);

  private:
    class Callback;
    class DeathRecipient;

    void onDied(uint64_t cookie);
    std::shared_ptr<Listener> listener();

    // Guards the connection; held while waiting for the daemon to register.
    std::mutex mLock;
    ::android::sp<IMfpFingerprint> mService;
    ::android::sp<::android::hardware::IBinder> mExt;
    const ::android::sp<Callback> mCallback;
    const ::android::sp<DeathRecipient> mDeathRecipient;
    uint64_t mGeneration = 0;

    // Separate from mLock: the callbacks of the daemon must not wait for a reconnection.
    std::mutex mListenerLock;
    std::weak_ptr<Listener> mListener;
};

}  // namespace aidl::android::hardware::biometrics::fingerprint
