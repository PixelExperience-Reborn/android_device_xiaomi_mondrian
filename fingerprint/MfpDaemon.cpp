/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include "MfpDaemon.h"

#include <android-base/logging.h>
#include <hidl/HidlBinderSupport.h>
#include <hidl/ServiceManagement.h>
#include <hwbinder/Parcel.h>

namespace aidl::android::hardware::biometrics::fingerprint {

namespace {

using ::android::sp;
using ::android::status_t;
using ::android::wp;
using ::android::hardware::hidl_death_recipient;
using ::android::hardware::hidl_vec;
using ::android::hardware::Return;
using ::android::hardware::Void;
using ::android::hardware::biometrics::fingerprint::V2_1::FingerprintAcquiredInfo;
using ::android::hardware::biometrics::fingerprint::V2_1::FingerprintError;
using ::android::hardware::biometrics::fingerprint::V2_1::IBiometricsFingerprintClientCallback;
using ::android::hidl::base::V1_0::IBase;

// The extension is served by mfp-daemon next to fingerprint HIDL 2.1 (sm8450-common
// vintf/manifest.xml). Its only method is extCmd(int32 cmd, int32 param) generates (int32),
// transaction 1 (FIRST_CALL_TRANSACTION). The call is made on the binder directly so that the
// stock vendor.xiaomi.hardware.fingerprintextension@1.0.so stays the daemon's alone.
constexpr char kExtDescriptor[] = "vendor.xiaomi.hardware.fingerprintextension@1.0::IXiaomiFingerprint";
constexpr char kInstance[] = "default";
constexpr uint32_t kExtCmdTransaction = 1;

}  // namespace

class MfpDaemon::Callback : public IBiometricsFingerprintClientCallback {
  public:
    explicit Callback(MfpDaemon* daemon) : mDaemon(daemon) {}

    Return<void> onEnrollResult(uint64_t, uint32_t fingerId, uint32_t, uint32_t remaining) override {
        if (auto listener = mDaemon->listener()) listener->onEnrollResult(fingerId, remaining);
        return Void();
    }

    Return<void> onAcquired(uint64_t, FingerprintAcquiredInfo info, int32_t vendorCode) override {
        if (auto listener = mDaemon->listener()) {
            listener->onAcquired(static_cast<int32_t>(info), vendorCode);
        }
        return Void();
    }

    Return<void> onAuthenticated(uint64_t, uint32_t fingerId, uint32_t,
                                 const hidl_vec<uint8_t>& token) override {
        if (auto listener = mDaemon->listener()) listener->onAuthenticated(fingerId, token);
        return Void();
    }

    Return<void> onError(uint64_t, FingerprintError error, int32_t vendorCode) override {
        if (auto listener = mDaemon->listener()) {
            listener->onError(static_cast<int32_t>(error), vendorCode);
        }
        return Void();
    }

    Return<void> onRemoved(uint64_t, uint32_t fingerId, uint32_t, uint32_t remaining) override {
        if (auto listener = mDaemon->listener()) listener->onRemoved(fingerId, remaining);
        return Void();
    }

    Return<void> onEnumerate(uint64_t, uint32_t fingerId, uint32_t, uint32_t remaining) override {
        if (auto listener = mDaemon->listener()) listener->onEnumerate(fingerId, remaining);
        return Void();
    }

  private:
    MfpDaemon* const mDaemon;
};

class MfpDaemon::DeathRecipient : public hidl_death_recipient {
  public:
    explicit DeathRecipient(MfpDaemon* daemon) : mDaemon(daemon) {}
    void serviceDied(uint64_t cookie, const wp<IBase>&) override { mDaemon->onDied(cookie); }

  private:
    MfpDaemon* const mDaemon;
};

MfpDaemon::MfpDaemon()
    : mCallback(new Callback(this)), mDeathRecipient(new DeathRecipient(this)) {}

MfpDaemon::~MfpDaemon() {
    std::lock_guard lock(mLock);
    if (mService != nullptr) {
        Return<bool> unlinked = mService->unlinkToDeath(mDeathRecipient);
        if (!unlinked.isOk()) LOG(DEBUG) << "mfp-daemon is gone already";
    }
}

sp<IMfpFingerprint> MfpDaemon::get(uint64_t* generation) {
    std::lock_guard lock(mLock);
    if (mService == nullptr) {
        // Waits for the daemon (class late_start) when it is not registered yet.
        sp<IMfpFingerprint> service = IMfpFingerprint::getService();
        if (service == nullptr) {
            LOG(ERROR) << "mfp-daemon is not available";
            return nullptr;
        }
        Return<uint64_t> deviceId = service->setNotify(mCallback);
        if (!deviceId.isOk() || deviceId == 0) {
            LOG(ERROR) << "mfp-daemon refused the callback";
            return nullptr;
        }
        sp<IBase> ext = ::android::hardware::details::getRawServiceInternal(
                kExtDescriptor, kInstance, true /* retry */, false /* getStub */);
        if (ext == nullptr) {
            LOG(ERROR) << "mfp-daemon does not serve " << kExtDescriptor;
            return nullptr;
        }
        ++mGeneration;
        Return<bool> linked = service->linkToDeath(mDeathRecipient, mGeneration);
        if (!linked.isOk() || !linked) LOG(WARNING) << "Cannot watch mfp-daemon for its death";
        mService = service;
        mExt = ::android::hardware::toBinder<IBase>(ext);
        LOG(INFO) << "Connected to mfp-daemon, device " << static_cast<uint64_t>(deviceId);
    }
    if (generation != nullptr) *generation = mGeneration;
    return mService;
}

sp<IMfpFingerprint> MfpDaemon::current() {
    std::lock_guard lock(mLock);
    return mService;
}

void MfpDaemon::setListener(std::weak_ptr<Listener> listener) {
    std::lock_guard lock(mListenerLock);
    mListener = std::move(listener);
}

std::shared_ptr<MfpDaemon::Listener> MfpDaemon::listener() {
    std::lock_guard lock(mListenerLock);
    return mListener.lock();
}

int32_t MfpDaemon::extCmd(int32_t cmd, int32_t param) {
    sp<::android::hardware::IBinder> ext;
    {
        std::lock_guard lock(mLock);
        ext = mExt;
    }
    if (ext == nullptr) return -ENODEV;

    ::android::hardware::Parcel data;
    ::android::hardware::Parcel reply;
    status_t err = data.writeInterfaceToken(kExtDescriptor);
    if (err == ::android::OK) err = data.writeInt32(cmd);
    if (err == ::android::OK) err = data.writeInt32(param);
    if (err == ::android::OK) {
        err = ext->transact(kExtCmdTransaction, data, &reply, 0 /* flags */,
                            [](::android::hardware::Parcel&) {});
    }
    ::android::hardware::Status status;
    if (err == ::android::OK) err = ::android::hardware::readFromParcel(&status, reply);
    if (err != ::android::OK || !status.isOk()) {
        LOG(ERROR) << "extCmd(" << cmd << ", " << param << ") failed: " << err << " "
                   << status.description();
        return err != ::android::OK ? err : -EIO;
    }
    int32_t result = 0;
    err = reply.readInt32(&result);
    if (err != ::android::OK) return err;
    LOG(DEBUG) << "extCmd(" << cmd << ", " << param << ") = " << result;
    return result;
}

void MfpDaemon::onDied(uint64_t cookie) {
    {
        std::lock_guard lock(mLock);
        if (cookie != mGeneration) return;
        LOG(ERROR) << "mfp-daemon died";
        mService = nullptr;
        mExt = nullptr;
    }
    if (auto l = listener()) l->onDaemonDied();
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
