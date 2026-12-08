/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <cstdint>
#include <mutex>
#include <string>

namespace aidl::android::hardware::biometrics::fingerprint {

// Lockout after rejected fingers, which an AIDL fingerprint HAL keeps itself (HIDL left it to
// the framework): kFailuresForTimed rejected fingers in a row lock the sensor for kTimedMs,
// kFailuresForPermanent lock it until the user confirms the credential (resetLockout). An
// accepted finger and resetLockout clear the count.
//
// The state is saved in the fingerprint directory of the user, so that neither a restart of the
// HAL nor a reboot resets the count. A timed lockout is saved with its end in CLOCK_BOOTTIME;
// read back it never lasts more than kTimedMs from then.
class LockoutTracker {
  public:
    enum class Mode { kNone, kTimed, kPermanent };

    static constexpr int32_t kFailuresForTimed = 5;
    static constexpr int32_t kFailuresForPermanent = 20;
    static constexpr int64_t kTimedMs = 30 * 1000;

    // Reads the saved state of the user from path (a missing or bad file is no lockout).
    void load(const std::string& path);

    Mode mode();
    // Milliseconds left of a timed lockout, 0 if none.
    int64_t timedRemainingMs();

    // A rejected finger; returns the mode it led to.
    Mode addFailure();
    // The daemon reported a lockout of its own (its trusted application counts too).
    void lockTimed();
    void lockPermanent();
    // An accepted finger or resetLockout.
    void reset();

  private:
    static int64_t nowMs();
    void startTimedLocked();
    void saveLocked();

    std::mutex mLock;
    std::string mPath;
    int32_t mFailures = 0;
    bool mPermanent = false;
    int64_t mTimedEndMs = 0;  // CLOCK_BOOTTIME
};

}  // namespace aidl::android::hardware::biometrics::fingerprint
