/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include "LockoutTracker.h"

#include <unistd.h>

#include <algorithm>
#include <cstdio>
#include <ctime>

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/stringprintf.h>
#include <android-base/strings.h>

namespace aidl::android::hardware::biometrics::fingerprint {

using ::android::base::ParseInt;
using ::android::base::ReadFileToString;
using ::android::base::Split;
using ::android::base::StringPrintf;
using ::android::base::Trim;
using ::android::base::WriteStringToFile;

int64_t LockoutTracker::nowMs() {
    timespec ts{};
    clock_gettime(CLOCK_BOOTTIME, &ts);
    return static_cast<int64_t>(ts.tv_sec) * 1000 + ts.tv_nsec / 1000000;
}

void LockoutTracker::load(const std::string& path) {
    std::lock_guard lock(mLock);
    mPath = path;
    mFailures = 0;
    mPermanent = false;
    mTimedEndMs = 0;

    std::string content;
    if (!ReadFileToString(path, &content)) return;  // no lockout yet
    // "<failures> <permanent> <end of the timed lockout>"
    const auto fields = Split(Trim(content), " ");
    int32_t failures;
    int32_t permanent;
    int64_t timedEndMs;
    if (fields.size() != 3 || !ParseInt(fields[0], &failures, 0) ||
        !ParseInt(fields[1], &permanent, 0, 1) || !ParseInt(fields[2], &timedEndMs, int64_t{0})) {
        LOG(ERROR) << "Ignoring the bad lockout state in " << path;
        return;
    }
    mFailures = failures;
    mPermanent = permanent != 0;
    // Saved in another boot the end may lie anywhere: a timed lockout never lasts longer than
    // its duration from now.
    const int64_t now = nowMs();
    mTimedEndMs = timedEndMs > now ? std::min(timedEndMs, now + kTimedMs) : 0;
    LOG(INFO) << "Lockout state: " << mFailures << " failures"
              << (mPermanent ? ", locked out" : "")
              << (mTimedEndMs ? ", locked out for a while" : "");
}

LockoutTracker::Mode LockoutTracker::mode() {
    std::lock_guard lock(mLock);
    if (mPermanent) return Mode::kPermanent;
    if (mTimedEndMs > nowMs()) return Mode::kTimed;
    return Mode::kNone;
}

int64_t LockoutTracker::timedRemainingMs() {
    std::lock_guard lock(mLock);
    return std::max<int64_t>(mTimedEndMs - nowMs(), 0);
}

LockoutTracker::Mode LockoutTracker::addFailure() {
    std::lock_guard lock(mLock);
    ++mFailures;
    Mode mode = Mode::kNone;
    if (mFailures >= kFailuresForPermanent) {
        mPermanent = true;
        mode = Mode::kPermanent;
    } else if (mFailures % kFailuresForTimed == 0) {
        startTimedLocked();
        mode = Mode::kTimed;
    }
    saveLocked();
    return mode;
}

void LockoutTracker::lockTimed() {
    std::lock_guard lock(mLock);
    if (mPermanent || mTimedEndMs > nowMs()) return;
    startTimedLocked();
    saveLocked();
}

void LockoutTracker::lockPermanent() {
    std::lock_guard lock(mLock);
    mPermanent = true;
    saveLocked();
}

void LockoutTracker::reset() {
    std::lock_guard lock(mLock);
    if (mFailures == 0 && !mPermanent && mTimedEndMs == 0) return;
    mFailures = 0;
    mPermanent = false;
    mTimedEndMs = 0;
    saveLocked();
}

void LockoutTracker::startTimedLocked() {
    mTimedEndMs = nowMs() + kTimedMs;
}

void LockoutTracker::saveLocked() {
    if (mPath.empty()) return;
    const std::string tmp = mPath + ".tmp";
    const std::string content =
            StringPrintf("%d %d %lld\n", mFailures, mPermanent ? 1 : 0,
                         static_cast<long long>(mTimedEndMs));
    if (!WriteStringToFile(content, tmp, 0600, getuid(), getgid()) ||
        rename(tmp.c_str(), mPath.c_str()) != 0) {
        PLOG(ERROR) << "Cannot save the lockout state to " << mPath;
        unlink(tmp.c_str());
    }
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
