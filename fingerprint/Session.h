/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <condition_variable>
#include <cstdint>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

#include <aidl/android/hardware/biometrics/common/BnCancellationSignal.h>
#include <aidl/android/hardware/biometrics/fingerprint/BnSession.h>
#include <aidl/android/hardware/biometrics/fingerprint/ISessionCallback.h>
#include <thread/WorkerThread.h>

#include "FodTouch.h"
#include "LockoutTracker.h"
#include "MfpDaemon.h"

namespace aidl::android::hardware::biometrics::fingerprint {

using common::ICancellationSignal;
using common::OperationContext;
using keymaster::HardwareAuthToken;

// A session of the framework for one user, on top of the Goodix daemon of the stock firmware
// (mfp-daemon, fingerprint HIDL 2.1 with the Xiaomi extension).
//
// The framework calls in on its binder threads; every call that talks to the daemon runs in
// order on the worker thread of the HAL. The daemon answers on the hwbinder thread through
// MfpDaemon::Listener. One operation (enroll, authenticate, detectInteraction, enumerate,
// remove) runs at a time.
//
// While an enroll, authenticate or detectInteraction runs, the HAL
//  - tells the FodEngine of the daemon the fingerprint state (extCmd 4), so that the daemon
//    lights the local high brightness mode of the panel under a finger and captures once the
//    panel reports it lit, as on HyperOS;
//  - turns on the fingerprint-on-display mode of the touch driver (FodTouch) unless SystemUI
//    asks to ignore display touches while the display shows UI, so that a finger is detected
//    on the lock screen, with the always-on display and with the display off; with the display
//    fully off only when "Unlock with screen off" is on in the fingerprint settings, which
//    SystemUI reports as isHardwareIgnoringTouches of the operation context.
class Session : public BnSession, public MfpDaemon::Listener {
  public:
    Session(int32_t sensorId, int32_t userId, std::shared_ptr<ISessionCallback> cb,
            std::shared_ptr<MfpDaemon> daemon, std::shared_ptr<FodTouch> fodTouch,
            WorkerThread* worker);
    ~Session() override;

    // Schedules the connection to the daemon and the active group of the user; called once,
    // after the session is held by a std::shared_ptr.
    void init();
    bool isClosed();

    // ISession
    ndk::ScopedAStatus generateChallenge() override;
    ndk::ScopedAStatus revokeChallenge(int64_t challenge) override;
    ndk::ScopedAStatus enroll(const HardwareAuthToken& hat,
                              std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus authenticate(int64_t operationId,
                                    std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus detectInteraction(std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus enumerateEnrollments() override;
    ndk::ScopedAStatus removeEnrollments(const std::vector<int32_t>& enrollmentIds) override;
    ndk::ScopedAStatus getAuthenticatorId() override;
    ndk::ScopedAStatus invalidateAuthenticatorId() override;
    ndk::ScopedAStatus resetLockout(const HardwareAuthToken& hat) override;
    ndk::ScopedAStatus close() override;
    ndk::ScopedAStatus onPointerDown(int32_t pointerId, int32_t x, int32_t y, float minor,
                                     float major) override;
    ndk::ScopedAStatus onPointerUp(int32_t pointerId) override;
    ndk::ScopedAStatus onUiReady() override;
    ndk::ScopedAStatus authenticateWithContext(int64_t operationId,
                                               const OperationContext& context,
                                               std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus enrollWithContext(const HardwareAuthToken& hat,
                                         const OperationContext& context,
                                         std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus detectInteractionWithContext(
            const OperationContext& context, std::shared_ptr<ICancellationSignal>* out) override;
    ndk::ScopedAStatus onPointerDownWithContext(const PointerContext& context) override;
    ndk::ScopedAStatus onPointerUpWithContext(const PointerContext& context) override;
    ndk::ScopedAStatus onContextChanged(const OperationContext& context) override;
    ndk::ScopedAStatus onPointerCancelWithContext(const PointerContext& context) override;
    ndk::ScopedAStatus setIgnoreDisplayTouches(bool shouldIgnore) override;

    // MfpDaemon::Listener
    void onEnrollResult(uint32_t fid, uint32_t remaining) override;
    void onAcquired(int32_t info, int32_t vendorCode) override;
    void onAuthenticated(uint32_t fid, const std::vector<uint8_t>& token) override;
    void onError(int32_t error, int32_t vendorCode) override;
    void onRemoved(uint32_t fid, uint32_t remaining) override;
    void onEnumerate(uint32_t fid, uint32_t remaining) override;
    void onDaemonDied() override;

  private:
    class CancellationSignal;

    enum class Op { kIdle, kEnroll, kAuthenticate, kDetect, kEnumerate, kRemove };

    // The operations that capture a finger, the only ones the FodEngine and the touch driver
    // are told about.
    static bool isCapture(Op op) {
        return op == Op::kEnroll || op == Op::kAuthenticate || op == Op::kDetect;
    }

    std::shared_ptr<Session> self();
    void schedule(std::function<void()> task);

    // Worker thread.
    ::android::sp<IMfpFingerprint> connect();
    void doEnroll(uint64_t seq, const HardwareAuthToken& hat);
    void doAuthenticate(uint64_t seq, int64_t operationId);
    void doDetect(uint64_t seq);
    void doCancel(uint64_t seq);
    void doEnumerate();
    void doRemove(const std::vector<int32_t>& ids);
    void doClose();
    // Starts a capture operation that the worker set up as mOp/mSeq.
    bool startCapture(Op op, uint64_t seq);
    // Ends the capture operation the daemon is running on the HAL's own account (a lockout, a
    // detected interaction, close): cancels it in the daemon and waits for the daemon to
    // confirm, without telling the framework.
    void stopCapture();
    // Tells the FodEngine that a capture ended.
    void sendCaptureEnd(Op op);

    // Any thread.
    uint64_t newOperation();
    void setContext(const OperationContext& context);
    void updateFodTouch();
    void startLockoutTimer();
    void lockoutTimerLoop();

    const int32_t mSensorId;
    const int32_t mUserId;
    const std::string mStoragePath;
    const std::shared_ptr<ISessionCallback> mCb;
    const std::shared_ptr<MfpDaemon> mDaemon;
    const std::shared_ptr<FodTouch> mFodTouch;
    WorkerThread* const mWorker;
    std::weak_ptr<Session> mSelf;

    LockoutTracker mLockout;

    std::mutex mLock;
    std::condition_variable mCond;
    bool mClosed = false;
    // Last operation the framework requested; a cancellation signal only acts on its own.
    uint64_t mRequestedSeq = 0;
    // The operation the daemon runs and its sequence number.
    Op mOp = Op::kIdle;
    uint64_t mSeq = 0;
    // stopCapture() waits for the CANCELED of the daemon.
    bool mStopping = false;
    bool mStopped = false;
    // enumerate / remove wait for the daemon.
    bool mListDone = false;
    std::optional<int32_t> mListError;
    std::vector<int32_t> mEnumerated;
    std::vector<int32_t> mRemoved;
    // Generation of the daemon the active group was set on.
    uint64_t mGeneration = 0;
    // From SystemUI and the operation context.
    bool mIgnoreDisplayTouches = false;
    bool mHardwareIgnoringTouches = false;
    common::DisplayState mDisplayState = common::DisplayState::UNKNOWN;
    bool mIsAod = false;

    // Sends onLockoutCleared when a timed lockout runs out.
    std::thread mLockoutThread;
    std::condition_variable mLockoutCond;
    bool mLockoutTimerArmed = false;
    bool mLockoutThreadExit = false;
};

}  // namespace aidl::android::hardware::biometrics::fingerprint
