/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include "Session.h"

#include <chrono>

#include <android-base/logging.h>
#include <android-base/stringprintf.h>

#include "AuthToken.h"

namespace aidl::android::hardware::biometrics::fingerprint {

namespace {

using ::android::sp;
using ::android::base::StringPrintf;
using ::android::hardware::hidl_array;
using ::android::hardware::Return;
using ::android::hardware::biometrics::fingerprint::V2_1::FingerprintAcquiredInfo;
using ::android::hardware::biometrics::fingerprint::V2_1::FingerprintError;
using ::android::hardware::biometrics::fingerprint::V2_1::RequestStatus;
using common::DisplayState;
using common::OperationState;

// As the HIDL adapter of the framework.
constexpr uint32_t kEnrollTimeoutSec = 60;
// The daemon confirms a cancel at once; enumerate and remove take a few hundred milliseconds
// in the trusted application.
constexpr auto kStopTimeout = std::chrono::seconds(1);
constexpr auto kListTimeout = std::chrono::seconds(5);

constexpr int32_t hidl(FingerprintError error) {
    return static_cast<int32_t>(error);
}

// FINGERPRINT_ERROR_LOCKOUT_PERMANENT of hardware/fingerprint.h, which the daemon reports
// through the 2.1 callback although types.hal of 2.1 ends with ERROR_VENDOR.
constexpr int32_t kErrorLockoutPermanent = 9;

bool isOk(const Return<RequestStatus>& status) {
    return status.isOk() && static_cast<RequestStatus>(status) == RequestStatus::SYS_OK;
}

// Fingerprint HIDL 2.1 error -> AIDL error. LOCKOUT and LOCKOUT_PERMANENT are lockouts in AIDL
// and are handled before this.
Error toAidlError(int32_t error) {
    switch (error) {
        case hidl(FingerprintError::ERROR_HW_UNAVAILABLE):
            return Error::HW_UNAVAILABLE;
        case hidl(FingerprintError::ERROR_UNABLE_TO_PROCESS):
            return Error::UNABLE_TO_PROCESS;
        case hidl(FingerprintError::ERROR_TIMEOUT):
            return Error::TIMEOUT;
        case hidl(FingerprintError::ERROR_NO_SPACE):
            return Error::NO_SPACE;
        case hidl(FingerprintError::ERROR_CANCELED):
            return Error::CANCELED;
        case hidl(FingerprintError::ERROR_UNABLE_TO_REMOVE):
            return Error::UNABLE_TO_REMOVE;
        case hidl(FingerprintError::ERROR_VENDOR):
            return Error::VENDOR;
        default:
            return Error::UNKNOWN;
    }
}

// Fingerprint HIDL 2.1 acquired info -> AIDL: the same values one higher (AIDL starts with
// UNKNOWN).
AcquiredInfo toAidlAcquired(int32_t info) {
    if (info >= static_cast<int32_t>(FingerprintAcquiredInfo::ACQUIRED_GOOD) &&
        info <= static_cast<int32_t>(FingerprintAcquiredInfo::ACQUIRED_VENDOR)) {
        return static_cast<AcquiredInfo>(info + 1);
    }
    return AcquiredInfo::UNKNOWN;
}

}  // namespace

class Session::CancellationSignal : public common::BnCancellationSignal {
  public:
    CancellationSignal(std::weak_ptr<Session> session, uint64_t seq)
        : mSession(std::move(session)), mSeq(seq) {}

    ndk::ScopedAStatus cancel() override {
        if (auto session = mSession.lock()) {
            session->schedule([session, seq = mSeq] { session->doCancel(seq); });
        }
        return ndk::ScopedAStatus::ok();
    }

  private:
    const std::weak_ptr<Session> mSession;
    const uint64_t mSeq;
};

Session::Session(int32_t sensorId, int32_t userId, std::shared_ptr<ISessionCallback> cb,
                 std::shared_ptr<MfpDaemon> daemon, std::shared_ptr<FodTouch> fodTouch,
                 WorkerThread* worker)
    : mSensorId(sensorId),
      mUserId(userId),
      // Created by vold (vold_prepare_subdirs) for each user, fingerprint_vendor_data_file.
      mStoragePath(StringPrintf("/data/vendor_de/%d/fpdata", userId)),
      mCb(std::move(cb)),
      mDaemon(std::move(daemon)),
      mFodTouch(std::move(fodTouch)),
      mWorker(worker) {}

Session::~Session() {
    {
        std::lock_guard lock(mLock);
        mLockoutThreadExit = true;
    }
    mLockoutCond.notify_all();
    if (mLockoutThread.joinable()) mLockoutThread.join();
}

std::shared_ptr<Session> Session::self() {
    return ref<Session>();
}

void Session::schedule(std::function<void()> task) {
    if (!mWorker->schedule(Callable::from(std::move(task)))) {
        LOG(ERROR) << "The worker queue is full, dropping a request";
    }
}

void Session::init() {
    schedule([self = self()] {
        self->mLockout.load(self->mStoragePath + "/hal_lockout");
        if (self->mLockout.mode() == LockoutTracker::Mode::kTimed) self->startLockoutTimer();
        if (self->connect() == nullptr) {
            LOG(ERROR) << "Sensor " << self->mSensorId << ": cannot set the user " << self->mUserId;
        }
    });
}

bool Session::isClosed() {
    std::lock_guard lock(mLock);
    return mClosed;
}

uint64_t Session::newOperation() {
    std::lock_guard lock(mLock);
    return ++mRequestedSeq;
}

// --- Worker thread ---------------------------------------------------------------------------

sp<IMfpFingerprint> Session::connect() {
    uint64_t generation = 0;
    sp<IMfpFingerprint> hal = mDaemon->get(&generation);
    if (hal == nullptr) return nullptr;
    if (generation != mGeneration) {
        // A new session or a restarted daemon: the daemon loads the templates of the user.
        if (!isOk(hal->setActiveGroup(mUserId, mStoragePath))) {
            LOG(ERROR) << "setActiveGroup(" << mUserId << ", " << mStoragePath << ") failed";
            return nullptr;
        }
        mGeneration = generation;
        LOG(INFO) << "Active group " << mUserId;
    }
    return hal;
}

bool Session::startCapture(Op op, uint64_t seq) {
    {
        std::lock_guard lock(mLock);
        if (mClosed) return false;
        mOp = op;
        mSeq = seq;
        updateFodTouch();
    }
    const int32_t state = op == Op::kEnroll ? ext::kEnrollStart : ext::kAuthStart;
    if (mDaemon->extCmd(ext::kFingerprintState, state) < 0) {
        LOG(WARNING) << "The FodEngine of mfp-daemon did not take state " << state;
    }
    return true;
}

void Session::sendCaptureEnd(Op op) {
    mDaemon->extCmd(ext::kFingerprintState, op == Op::kEnroll ? ext::kEnrollStop : ext::kAuthStop);
}

void Session::stopCapture() {
    sp<IMfpFingerprint> hal = mDaemon->current();
    if (hal == nullptr) return;  // died: nothing runs any more
    std::unique_lock lock(mLock);
    mStopping = true;
    mStopped = false;
    lock.unlock();
    if (!isOk(hal->cancel())) LOG(WARNING) << "cancel failed";
    lock.lock();
    if (!mCond.wait_for(lock, kStopTimeout, [this] { return mStopped; })) {
        LOG(WARNING) << "mfp-daemon did not confirm the cancel";
    }
    mStopping = false;
}

void Session::doEnroll(uint64_t seq, const HardwareAuthToken& hat) {
    sp<IMfpFingerprint> hal = connect();
    if (hal == nullptr) {
        mCb->onError(Error::HW_UNAVAILABLE, 0);
        return;
    }
    if (!startCapture(Op::kEnroll, seq)) return;
    const std::vector<uint8_t> token = toHidlAuthToken(hat);
    if (!isOk(hal->enroll(hidl_array<uint8_t, 69>(token.data()), mUserId, kEnrollTimeoutSec))) {
        LOG(ERROR) << "enroll failed";
        {
            std::lock_guard lock(mLock);
            if (mOp != Op::kEnroll || mSeq != seq) return;
            mOp = Op::kIdle;
            updateFodTouch();
        }
        sendCaptureEnd(Op::kEnroll);
        mCb->onError(Error::UNABLE_TO_PROCESS, 0);
    }
}

void Session::doAuthenticate(uint64_t seq, int64_t operationId) {
    switch (mLockout.mode()) {
        case LockoutTracker::Mode::kPermanent:
            mCb->onLockoutPermanent();
            return;
        case LockoutTracker::Mode::kTimed:
            mCb->onLockoutTimed(mLockout.timedRemainingMs());
            return;
        case LockoutTracker::Mode::kNone:
            break;
    }
    sp<IMfpFingerprint> hal = connect();
    if (hal == nullptr) {
        mCb->onError(Error::HW_UNAVAILABLE, 0);
        return;
    }
    if (!startCapture(Op::kAuthenticate, seq)) return;
    if (!isOk(hal->authenticate(static_cast<uint64_t>(operationId), mUserId))) {
        LOG(ERROR) << "authenticate failed";
        {
            std::lock_guard lock(mLock);
            if (mOp != Op::kAuthenticate || mSeq != seq) return;
            mOp = Op::kIdle;
            updateFodTouch();
        }
        sendCaptureEnd(Op::kAuthenticate);
        mCb->onError(Error::UNABLE_TO_PROCESS, 0);
    }
}

void Session::doDetect(uint64_t seq) {
    sp<IMfpFingerprint> hal = connect();
    if (hal == nullptr) {
        mCb->onError(Error::HW_UNAVAILABLE, 0);
        return;
    }
    // The daemon has no detection of its own that lights the panel: an authentication without
    // an operation whose result only means that a finger was there.
    if (!startCapture(Op::kDetect, seq)) return;
    if (!isOk(hal->authenticate(0, mUserId))) {
        LOG(ERROR) << "authenticate for detectInteraction failed";
        {
            std::lock_guard lock(mLock);
            if (mOp != Op::kDetect || mSeq != seq) return;
            mOp = Op::kIdle;
            updateFodTouch();
        }
        sendCaptureEnd(Op::kDetect);
        mCb->onError(Error::UNABLE_TO_PROCESS, 0);
    }
}

void Session::doCancel(uint64_t seq) {
    Op op;
    {
        std::lock_guard lock(mLock);
        if (!isCapture(mOp) || mSeq != seq) return;  // over already
        op = mOp;
        mOp = Op::kIdle;
        updateFodTouch();
    }
    stopCapture();
    sendCaptureEnd(op);
    mCb->onError(Error::CANCELED, 0);
}

void Session::doEnumerate() {
    sp<IMfpFingerprint> hal = connect();
    if (hal == nullptr) {
        mCb->onError(Error::HW_UNAVAILABLE, 0);
        return;
    }
    std::unique_lock lock(mLock);
    mOp = Op::kEnumerate;
    mEnumerated.clear();
    mListDone = false;
    mListError.reset();
    lock.unlock();

    bool ok = isOk(hal->enumerate());

    lock.lock();
    if (ok && !mCond.wait_for(lock, kListTimeout, [this] { return mListDone; })) {
        LOG(ERROR) << "mfp-daemon did not finish the enumeration";
        ok = false;
    }
    ok = ok && !mListError.has_value();
    const std::vector<int32_t> ids = mEnumerated;
    mOp = Op::kIdle;
    lock.unlock();

    // A partial list would make the framework drop the enrollments missing from it.
    if (!ok) {
        mCb->onError(Error::UNABLE_TO_PROCESS, 0);
        return;
    }
    mCb->onEnrollmentsEnumerated(ids);
}

void Session::doRemove(const std::vector<int32_t>& ids) {
    sp<IMfpFingerprint> hal = connect();
    if (hal == nullptr) {
        mCb->onError(Error::HW_UNAVAILABLE, 0);
        return;
    }
    std::vector<int32_t> removed;
    bool failed = false;
    // One by one: removing finger 0 would remove the whole group.
    for (int32_t id : ids) {
        if (id == 0) continue;
        std::unique_lock lock(mLock);
        mOp = Op::kRemove;
        mRemoved.clear();
        mListDone = false;
        mListError.reset();
        lock.unlock();

        bool ok = isOk(hal->remove(mUserId, static_cast<uint32_t>(id)));

        lock.lock();
        if (ok && !mCond.wait_for(lock, kListTimeout, [this] { return mListDone; })) {
            LOG(ERROR) << "mfp-daemon did not confirm the removal of " << id;
            ok = false;
        }
        ok = ok && !mListError.has_value();
        if (ok) {
            // The daemon reports the finger it removed, or none when it had no such template;
            // either way the enrollment is gone.
            removed.push_back(id);
        } else {
            failed = true;
        }
        lock.unlock();
    }
    {
        std::lock_guard lock(mLock);
        mOp = Op::kIdle;
    }
    if (failed && removed.empty()) {
        mCb->onError(Error::UNABLE_TO_REMOVE, 0);
        return;
    }
    mCb->onEnrollmentsRemoved(removed);
}

void Session::doClose() {
    Op op;
    {
        std::lock_guard lock(mLock);
        if (mClosed) return;
        op = mOp;
        mOp = Op::kIdle;
        mClosed = true;
        updateFodTouch();
        mLockoutThreadExit = true;
    }
    mLockoutCond.notify_all();
    if (mLockoutThread.joinable()) mLockoutThread.join();
    if (isCapture(op)) {
        stopCapture();
        sendCaptureEnd(op);
    }
    mCb->onSessionClosed();
}

// --- Lockout -------------------------------------------------------------------------------

void Session::startLockoutTimer() {
    std::lock_guard lock(mLock);
    if (mClosed || mLockoutThreadExit) return;
    mLockoutTimerArmed = true;
    if (!mLockoutThread.joinable()) mLockoutThread = std::thread(&Session::lockoutTimerLoop, this);
    mLockoutCond.notify_all();
}

void Session::lockoutTimerLoop() {
    std::unique_lock lock(mLock);
    while (!mLockoutThreadExit) {
        if (!mLockoutTimerArmed) {
            mLockoutCond.wait(lock);
            continue;
        }
        const int64_t remainingMs = mLockout.timedRemainingMs();
        if (remainingMs > 0) {
            mLockoutCond.wait_for(lock, std::chrono::milliseconds(remainingMs));
            continue;
        }
        mLockoutTimerArmed = false;
        // A permanent lockout may have followed, or resetLockout cleared it already.
        if (mLockout.mode() != LockoutTracker::Mode::kNone) continue;
        lock.unlock();
        LOG(INFO) << "Timed lockout over";
        mCb->onLockoutCleared();
        lock.lock();
    }
}

// --- Operation context and the touch driver --------------------------------------------------

// mLock held.
void Session::updateFodTouch() {
    // With the display off or showing the always-on display no UI covers the sensor, and the
    // finger on the sensor is what wakes the device: the touches SystemUI ignores through
    // setIgnoreDisplayTouches are those over UI on top of the sensor (the shade, the bouncer).
    // There the operation context only says whether the screen is fully off with "Unlock with
    // screen off" turned off in the fingerprint settings, when a finger must not unlock
    // (LogContextInteractor of SystemUI): the daemon captures by itself once the touch driver
    // reports a finger, so the FOD mode stays off then.
    const bool noUi = mDisplayState == DisplayState::NO_UI ||
                      mDisplayState == DisplayState::AOD || mIsAod;
    const bool ignoring =
            noUi ? mHardwareIgnoringTouches : (mIgnoreDisplayTouches || mHardwareIgnoringTouches);
    mFodTouch->set(!mClosed && isCapture(mOp) && !ignoring);
}

void Session::setContext(const OperationContext& context) {
    std::lock_guard lock(mLock);
    mDisplayState = context.displayState;
    mIsAod = context.isAod;
    mHardwareIgnoringTouches =
            context.operationState.has_value() &&
            context.operationState->getTag() == OperationState::fingerprintOperationState &&
            context.operationState->get<OperationState::fingerprintOperationState>()
                    .isHardwareIgnoringTouches;
    updateFodTouch();
}

// --- ISession ------------------------------------------------------------------------------

ndk::ScopedAStatus Session::generateChallenge() {
    schedule([self = self()] {
        sp<IMfpFingerprint> hal = self->connect();
        Return<uint64_t> challenge = hal != nullptr ? hal->preEnroll() : Return<uint64_t>(0);
        if (hal == nullptr || !challenge.isOk()) {
            self->mCb->onError(Error::HW_UNAVAILABLE, 0);
            return;
        }
        self->mCb->onChallengeGenerated(static_cast<int64_t>(static_cast<uint64_t>(challenge)));
    });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::revokeChallenge(int64_t challenge) {
    schedule([self = self(), challenge] {
        sp<IMfpFingerprint> hal = self->connect();
        if (hal == nullptr || !hal->postEnroll().isOk()) {
            self->mCb->onError(Error::HW_UNAVAILABLE, 0);
            return;
        }
        self->mCb->onChallengeRevoked(challenge);
    });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::enroll(const HardwareAuthToken& hat,
                                   std::shared_ptr<ICancellationSignal>* out) {
    const uint64_t seq = newOperation();
    schedule([self = self(), seq, hat] { self->doEnroll(seq, hat); });
    *out = ndk::SharedRefBase::make<CancellationSignal>(self(), seq);
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::authenticate(int64_t operationId,
                                         std::shared_ptr<ICancellationSignal>* out) {
    const uint64_t seq = newOperation();
    schedule([self = self(), seq, operationId] { self->doAuthenticate(seq, operationId); });
    *out = ndk::SharedRefBase::make<CancellationSignal>(self(), seq);
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::detectInteraction(std::shared_ptr<ICancellationSignal>* out) {
    const uint64_t seq = newOperation();
    schedule([self = self(), seq] { self->doDetect(seq); });
    *out = ndk::SharedRefBase::make<CancellationSignal>(self(), seq);
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::enumerateEnrollments() {
    schedule([self = self()] { self->doEnumerate(); });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::removeEnrollments(const std::vector<int32_t>& enrollmentIds) {
    schedule([self = self(), enrollmentIds] { self->doRemove(enrollmentIds); });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::getAuthenticatorId() {
    schedule([self = self()] {
        sp<IMfpFingerprint> hal = self->connect();
        Return<uint64_t> id = hal != nullptr ? hal->getAuthenticatorId() : Return<uint64_t>(0);
        if (hal == nullptr || !id.isOk()) {
            self->mCb->onError(Error::HW_UNAVAILABLE, 0);
            return;
        }
        self->mCb->onAuthenticatorIdRetrieved(static_cast<int64_t>(static_cast<uint64_t>(id)));
    });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::invalidateAuthenticatorId() {
    // Fingerprint HIDL 2.1 has no invalidation: the trusted application of the daemon changes
    // the authenticator id itself, with each new enrollment. The framework gets the current id.
    schedule([self = self()] {
        sp<IMfpFingerprint> hal = self->connect();
        Return<uint64_t> id = hal != nullptr ? hal->getAuthenticatorId() : Return<uint64_t>(0);
        if (hal == nullptr || !id.isOk()) {
            self->mCb->onError(Error::HW_UNAVAILABLE, 0);
            return;
        }
        self->mCb->onAuthenticatorIdInvalidated(static_cast<int64_t>(static_cast<uint64_t>(id)));
    });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::resetLockout(const HardwareAuthToken& hat) {
    schedule([self = self(), hat] {
        if (hat.mac.empty()) {
            LOG(ERROR) << "resetLockout without a token";
            self->mCb->onError(Error::UNABLE_TO_PROCESS, 0);
            return;
        }
        self->mLockout.reset();
        {
            std::lock_guard lock(self->mLock);
            self->mLockoutTimerArmed = false;
        }
        self->mCb->onLockoutCleared();
    });
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::close() {
    schedule([self = self()] { self->doClose(); });
    return ndk::ScopedAStatus::ok();
}

// SystemUI reports the finger on the sensor; the touch driver reports it to the daemon
// directly (halHandlesDisplayTouches is false only so that SystemUI keeps the UDFPS UI).
ndk::ScopedAStatus Session::onPointerDown(int32_t, int32_t, int32_t, float, float) {
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::onPointerUp(int32_t) {
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::onUiReady() {
    // halControlsIllumination: the daemon lights the sensor area itself.
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::authenticateWithContext(int64_t operationId,
                                                    const OperationContext& context,
                                                    std::shared_ptr<ICancellationSignal>* out) {
    setContext(context);
    return authenticate(operationId, out);
}

ndk::ScopedAStatus Session::enrollWithContext(const HardwareAuthToken& hat,
                                              const OperationContext& context,
                                              std::shared_ptr<ICancellationSignal>* out) {
    setContext(context);
    return enroll(hat, out);
}

ndk::ScopedAStatus Session::detectInteractionWithContext(
        const OperationContext& context, std::shared_ptr<ICancellationSignal>* out) {
    setContext(context);
    return detectInteraction(out);
}

ndk::ScopedAStatus Session::onPointerDownWithContext(const PointerContext&) {
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::onPointerUpWithContext(const PointerContext&) {
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::onContextChanged(const OperationContext& context) {
    setContext(context);
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::onPointerCancelWithContext(const PointerContext&) {
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Session::setIgnoreDisplayTouches(bool shouldIgnore) {
    std::lock_guard lock(mLock);
    mIgnoreDisplayTouches = shouldIgnore;
    updateFodTouch();
    return ndk::ScopedAStatus::ok();
}

// --- mfp-daemon (hwbinder thread) ------------------------------------------------------------

void Session::onEnrollResult(uint32_t fid, uint32_t remaining) {
    {
        std::lock_guard lock(mLock);
        if (mOp != Op::kEnroll) return;
        if (remaining == 0) {
            mOp = Op::kIdle;
            updateFodTouch();
        }
    }
    if (remaining == 0) schedule([self = self()] { self->sendCaptureEnd(Op::kEnroll); });
    mCb->onEnrollmentProgress(static_cast<int32_t>(fid), static_cast<int32_t>(remaining));
}

void Session::onAcquired(int32_t info, int32_t vendorCode) {
    {
        std::lock_guard lock(mLock);
        // A detection only reports the interaction.
        if (mOp != Op::kEnroll && mOp != Op::kAuthenticate) return;
    }
    const AcquiredInfo acquired = toAidlAcquired(info);
    mCb->onAcquired(acquired, acquired == AcquiredInfo::VENDOR ? vendorCode : 0);
}

void Session::onAuthenticated(uint32_t fid, const std::vector<uint8_t>& token) {
    Op op;
    {
        std::lock_guard lock(mLock);
        op = mOp;
        if (op != Op::kAuthenticate && op != Op::kDetect) return;
        // A detection ends with any finger; an authentication with an accepted one.
        if (op == Op::kDetect || fid != 0) {
            mOp = Op::kIdle;
            updateFodTouch();
        }
    }

    if (op == Op::kDetect) {
        mCb->onInteractionDetected();
        // The daemon goes on authenticating until it is cancelled.
        schedule([self = self()] {
            self->stopCapture();
            self->sendCaptureEnd(Op::kDetect);
        });
        return;
    }

    if (fid != 0) {
        // The daemon ends the authentication with an accepted finger.
        schedule([self = self()] { self->sendCaptureEnd(Op::kAuthenticate); });
        std::optional<HardwareAuthToken> hat = fromHidlAuthToken(token);
        if (!hat.has_value()) {
            LOG(ERROR) << "mfp-daemon accepted a finger without a valid token";
            mCb->onError(Error::UNABLE_TO_PROCESS, 0);
            return;
        }
        mLockout.reset();
        mCb->onAuthenticationSucceeded(static_cast<int32_t>(fid), *hat);
        return;
    }

    mCb->onAuthenticationFailed();
    const LockoutTracker::Mode mode = mLockout.addFailure();
    if (mode == LockoutTracker::Mode::kNone) return;  // the authentication goes on

    {
        std::lock_guard lock(mLock);
        if (mOp != Op::kAuthenticate) return;
        mOp = Op::kIdle;
        updateFodTouch();
    }
    if (mode == LockoutTracker::Mode::kTimed) {
        LOG(INFO) << "Locked out for " << LockoutTracker::kTimedMs << " ms";
        mCb->onLockoutTimed(LockoutTracker::kTimedMs);
        startLockoutTimer();
    } else {
        LOG(INFO) << "Locked out until the credential is confirmed";
        mCb->onLockoutPermanent();
    }
    schedule([self = self()] {
        self->stopCapture();
        self->sendCaptureEnd(Op::kAuthenticate);
    });
}

void Session::onError(int32_t error, int32_t vendorCode) {
    Op op;
    {
        std::lock_guard lock(mLock);
        if (error == hidl(FingerprintError::ERROR_CANCELED) && mStopping) {
            mStopped = true;
            mCond.notify_all();
            return;
        }
        op = mOp;
        if (op == Op::kEnumerate || op == Op::kRemove) {
            mListError = error;
            mListDone = true;
            mCond.notify_all();
            return;
        }
        if (!isCapture(op)) {
            LOG(DEBUG) << "Error " << error << " without an operation";
            return;
        }
        mOp = Op::kIdle;
        updateFodTouch();
    }
    schedule([self = self(), op] { self->sendCaptureEnd(op); });

    // The trusted application of the daemon keeps a lockout of its own.
    const bool timed = error == hidl(FingerprintError::ERROR_LOCKOUT);
    if (timed || error == kErrorLockoutPermanent) {
        if (timed) {
            mLockout.lockTimed();
        } else {
            mLockout.lockPermanent();
        }
        if (op != Op::kAuthenticate) {
            mCb->onError(Error::UNABLE_TO_PROCESS, 0);
        } else if (timed) {
            mCb->onLockoutTimed(mLockout.timedRemainingMs());
            startLockoutTimer();
        } else {
            mCb->onLockoutPermanent();
        }
        return;
    }

    const Error aidlError = toAidlError(error);
    mCb->onError(aidlError, aidlError == Error::VENDOR ? vendorCode : 0);
}

void Session::onRemoved(uint32_t fid, uint32_t remaining) {
    std::lock_guard lock(mLock);
    if (mOp != Op::kRemove) return;
    if (fid != 0) mRemoved.push_back(static_cast<int32_t>(fid));
    if (remaining == 0) {
        mListDone = true;
        mCond.notify_all();
    }
}

void Session::onEnumerate(uint32_t fid, uint32_t remaining) {
    std::lock_guard lock(mLock);
    if (mOp != Op::kEnumerate) return;
    if (fid != 0) mEnumerated.push_back(static_cast<int32_t>(fid));
    if (remaining == 0) {
        mListDone = true;
        mCond.notify_all();
    }
}

void Session::onDaemonDied() {
    Op op;
    {
        std::lock_guard lock(mLock);
        op = mOp;
        // Wake a worker waiting for the daemon; enumerate and remove report the error there.
        mStopped = true;
        if (op == Op::kEnumerate || op == Op::kRemove) {
            mListError = hidl(FingerprintError::ERROR_HW_UNAVAILABLE);
            mListDone = true;
        } else {
            mOp = Op::kIdle;
        }
        mCond.notify_all();
        updateFodTouch();
    }
    if (isCapture(op)) mCb->onError(Error::HW_UNAVAILABLE, 0);
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
