/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include <cstdlib>
#include <string>

#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <hidl/HidlTransportSupport.h>

#include "Fingerprint.h"

using ::aidl::android::hardware::biometrics::fingerprint::Fingerprint;

int main() {
    // hwbinder, joined by this thread below: the callbacks and the death notice of mfp-daemon,
    // and the notice of its registration that MfpDaemon waits for. Two threads, so that a
    // registration notice never waits behind a callback; the binder driver still delivers the
    // oneway callbacks of the daemon one after another.
    ::android::hardware::configureRpcThreadpool(2, true /* callerWillJoin */);

    // binder: the framework.
    ABinderProcess_setThreadPoolMaxThreadCount(2);
    ABinderProcess_startThreadPool();

    std::shared_ptr<Fingerprint> hal = ndk::SharedRefBase::make<Fingerprint>();
    const std::string instance = std::string(Fingerprint::descriptor) + "/default";
    binder_status_t status = AServiceManager_addService(hal->asBinder().get(), instance.c_str());
    CHECK_EQ(status, STATUS_OK) << "Cannot register " << instance;
    LOG(INFO) << "Registered " << instance;

    ::android::hardware::joinRpcThreadpool();
    return EXIT_FAILURE;  // joinRpcThreadpool does not return
}
