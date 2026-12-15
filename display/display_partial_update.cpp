/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// Partial update switch of mondrian.
//
// The panel timings of the DTBO declare partial update (tools/stock_kernel.py of
// sm8450-common), so the msm display driver reports a region of interest alignment and the
// stock composer (vendor.qti.hardware.display.composer-service) sends only the changed rows of
// a frame. The composer starts with partial update on; its IDisplayConfig AIDL service turns it
// off or on with controlPartialUpdate(PRIMARY, enable), and the composer then commits a full
// frame. The choice is persist.sys.pe.partial_update ("1": on, off when unset), set by
// Settings > Display > Screen resolution. It is applied whenever it changes and again after
// every start of the composer, which starts with partial update on.
//
// The call is made on the binder of the service with libbinder_ndk: the stub of the stock
// interface (vendor.qti.hardware.display.config, stable since version 1) is not part of the
// build, and the one method used keeps its transaction code in every frozen version.

#include <android/binder_auto_utils.h>
#include <android/binder_ibinder.h>
#include <android/binder_manager.h>
#include <android/binder_parcel.h>
#include <android/binder_process.h>
#include <android/binder_status.h>
#include <sys/system_properties.h>

#include <chrono>
#include <condition_variable>
#include <mutex>
#include <optional>
#include <string>
#include <thread>

#include <android-base/logging.h>
#include <android-base/properties.h>

namespace {

using namespace std::chrono_literals;

constexpr char kProperty[] = "persist.sys.pe.partial_update";
constexpr char kDescriptor[] = "vendor.qti.hardware.display.config.IDisplayConfig";
constexpr char kInstance[] = "vendor.qti.hardware.display.config.IDisplayConfig/default";
// controlPartialUpdate(in DisplayType dpy, in boolean enable) is the 12th method of
// IDisplayConfig in version 1 and in every later version.
constexpr transaction_code_t kControlPartialUpdate = FIRST_CALL_TRANSACTION + 11;
// DisplayType.PRIMARY (INVALID is 0).
constexpr int32_t kDisplayPrimary = 1;
// The composer refuses the call until its primary display is ready; it is asked again.
constexpr auto kRetryInterval = 2s;
constexpr int kRetries = 15;

void* OnCreate(void* args) {
    return args;
}

void OnDestroy(void* /* userData */) {}

binder_status_t OnTransact(AIBinder* /* binder */, transaction_code_t /* code */,
                           const AParcel* /* in */, AParcel* /* out */) {
    return STATUS_UNKNOWN_TRANSACTION;
}

// The client side of the interface: binders of the service are associated with it, which makes
// each transaction start with the interface token.
const AIBinder_Class* DisplayConfigClass() {
    static const AIBinder_Class* clazz =
            AIBinder_Class_define(kDescriptor, OnCreate, OnDestroy, OnTransact);
    return clazz;
}

class PartialUpdate {
  public:
    // Follows the choice in kProperty, also before Settings sets it the first time.
    [[noreturn]] void WatchProperty() {
        const prop_info* info = nullptr;
        while ((info = __system_property_find(kProperty)) == nullptr) {
            Set(false);
            // Wakes up when the property is created (or any other property changes).
            android::base::WaitForPropertyCreation(kProperty, std::chrono::hours(24));
        }
        while (true) {
            // The serial is taken before the value, so a change in between ends the wait at once.
            uint32_t serial = __system_property_serial(info);
            Set(android::base::GetBoolProperty(kProperty, false));
            uint32_t next;
            __system_property_wait(info, serial, &next, nullptr);
        }
    }

    // Connects to the composer, applies the choice and does it again whenever the composer dies.
    [[noreturn]] void ServeComposer() {
        ndk::ScopedAIBinder_DeathRecipient recipient(AIBinder_DeathRecipient_new(OnComposerDied));
        while (true) {
            ndk::SpAIBinder binder(AServiceManager_waitForService(kInstance));
            if (binder.get() == nullptr || !AIBinder_associateClass(binder.get(),
                                                                   DisplayConfigClass())) {
                LOG(ERROR) << "no usable " << kInstance << ", retrying";
                std::this_thread::sleep_for(kRetryInterval);
                continue;
            }
            // A binder of a composer that just died is dead already; wait for the new one.
            if (AIBinder_linkToDeath(binder.get(), recipient.get(), this) != STATUS_OK) {
                LOG(WARNING) << "cannot watch " << kInstance << ", retrying";
                std::this_thread::sleep_for(kRetryInterval);
                continue;
            }
            std::unique_lock lock(mLock);
            mBinder = binder;
            mApplied.reset();
            mFailures = 0;
            while (mBinder.get() != nullptr) {
                if (mWanted.has_value() && mApplied != mWanted && mFailures < kRetries) {
                    bool enable = *mWanted;
                    ndk::SpAIBinder target = mBinder;
                    lock.unlock();
                    bool ok = Apply(target.get(), enable);
                    lock.lock();
                    if (ok) {
                        mApplied = enable;
                        mFailures = 0;
                    } else if (++mFailures < kRetries) {
                        mChanged.wait_for(lock, kRetryInterval);
                    }
                    continue;
                }
                mChanged.wait(lock);
            }
        }
    }

  private:
    void Set(bool enable) {
        std::lock_guard lock(mLock);
        if (mWanted == enable) return;
        mWanted = enable;
        mFailures = 0;
        mChanged.notify_all();
    }

    static void OnComposerDied(void* cookie) {
        auto* self = static_cast<PartialUpdate*>(cookie);
        LOG(INFO) << "display composer died, waiting for it to come back";
        std::lock_guard lock(self->mLock);
        self->mBinder = ndk::SpAIBinder();
        self->mChanged.notify_all();
    }

    static bool Apply(AIBinder* binder, bool enable) {
        AParcel* in = nullptr;
        binder_status_t status = AIBinder_prepareTransaction(binder, &in);
        if (status != STATUS_OK) {
            LOG(ERROR) << "prepare controlPartialUpdate: " << status;
            return false;
        }
        ndk::ScopedAParcel request(in);
        if (AParcel_writeInt32(in, kDisplayPrimary) != STATUS_OK ||
            AParcel_writeBool(in, enable) != STATUS_OK) {
            LOG(ERROR) << "cannot write controlPartialUpdate";
            return false;
        }
        AParcel* out = nullptr;
        AParcel* sent = request.release();
        status = AIBinder_transact(binder, kControlPartialUpdate, &sent, &out, 0);
        ndk::ScopedAParcel reply(out);
        if (status != STATUS_OK) {
            LOG(ERROR) << "controlPartialUpdate: transaction failed, " << status;
            return false;
        }
        AStatus* result = nullptr;
        status = AParcel_readStatusHeader(reply.get(), &result);
        ndk::ScopedAStatus call(result);
        if (status != STATUS_OK || !call.isOk()) {
            LOG(WARNING) << "controlPartialUpdate(" << enable << ") refused: "
                         << (status != STATUS_OK ? std::to_string(status) : call.getDescription());
            return false;
        }
        LOG(INFO) << "partial update " << (enable ? "on" : "off");
        return true;
    }

    std::mutex mLock;
    std::condition_variable mChanged;
    ndk::SpAIBinder mBinder;
    std::optional<bool> mWanted;
    std::optional<bool> mApplied;
    int mFailures = 0;
};

}  // namespace

int main(int /* argc */, char** argv) {
    android::base::InitLogging(argv);
    // A binder thread delivers the death notification of the composer.
    ABinderProcess_setThreadPoolMaxThreadCount(1);
    ABinderProcess_startThreadPool();
    static PartialUpdate partial_update;
    std::thread([] { partial_update.WatchProperty(); }).detach();
    partial_update.ServeComposer();
}
