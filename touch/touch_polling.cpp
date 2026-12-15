/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// High touch polling rate of mondrian.
//
// goodix_core (stock OS3.0.8.0 vendor_dlkm) reports touches at 240 Hz after probe. Its
// switch_report_rate attribute sends the report rate command of the controller: "0" asks for
// 240 Hz, any other value for 480 Hz. The driver sends the command only when the value differs
// from the last one it sent, and it resets the controller on every resume (brl_resume), which
// brings it back to 240 Hz without sending anything. So the choice is applied again after each
// resume: xiaomi_touch announces the end of the resume work on its suspend_state attribute
// (0 after resume, 1 after suspend, with sysfs_notify). To make the driver send 480 Hz again,
// 240 Hz is asked for first; when the driver last sent 240 Hz that first write sends nothing.
//
// The choice is persist.sys.pe.touch_high_polling_rate ("1": 480 Hz), set by Settings.

#include <fcntl.h>
#include <poll.h>
#include <sys/system_properties.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <mutex>
#include <optional>
#include <string>
#include <thread>

#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/properties.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>

namespace {

using namespace std::chrono_literals;

constexpr char kProperty[] = "persist.sys.pe.touch_high_polling_rate";
// goodix_core: the "goodix_ts" platform device (id 0).
constexpr char kReportRateNode[] = "/sys/devices/platform/goodix_ts.0/switch_report_rate";
// xiaomi_touch: the touch_dev device of the "touch" class (/sys/class/touch/touch_dev).
constexpr char kSuspendStateNode[] = "/sys/devices/virtual/touch/touch_dev/suspend_state";

// The resume work queues the work that restores the touch modes right before it reports the
// resume, and touch_report starts its own resume handling on the same notification; the report
// rate command goes after them.
constexpr auto kResumeSettleTime = 300ms;
// The touch modules load early in boot; this service starts later, so the nodes are expected.
constexpr auto kNodeRetryInterval = 1s;

class TouchPolling {
  public:
    void SetHigh(bool high) {
        std::lock_guard lock(mLock);
        if (mHigh == high) return;
        mHigh = high;
        ApplyLocked("setting");
    }

    void SetResumed(bool resumed) {
        std::lock_guard lock(mLock);
        if (mResumed == resumed) return;
        mResumed = resumed;
        if (resumed) ApplyLocked("resume");
    }

  private:
    // Sends the choice while the controller is awake; a choice made while it sleeps is sent
    // at the next resume.
    void ApplyLocked(const char* reason) {
        if (!mHigh.has_value() || !mResumed.value_or(false)) return;
        bool ok = WriteReportRate("0");
        if (*mHigh) ok = WriteReportRate("1") && ok;
        LOG(INFO) << "touch report rate " << (*mHigh ? "480" : "240") << " Hz (" << reason
                  << (ok ? ")" : ", not applied)");
    }

    static bool WriteReportRate(const char* value) {
        if (android::base::WriteStringToFile(value, kReportRateNode)) return true;
        PLOG(ERROR) << "write " << value << " to " << kReportRateNode;
        return false;
    }

    std::mutex mLock;
    std::optional<bool> mHigh;
    std::optional<bool> mResumed;
};

// Follows the choice in kProperty, also before Settings sets it the first time.
[[noreturn]] void WatchProperty(TouchPolling* polling) {
    const prop_info* info = nullptr;
    while ((info = __system_property_find(kProperty)) == nullptr) {
        polling->SetHigh(false);
        // Wakes up when the property is created (or any other property changes).
        android::base::WaitForPropertyCreation(kProperty, std::chrono::hours(24));
    }
    while (true) {
        // The serial is taken before the value, so a change in between ends the wait at once.
        uint32_t serial = __system_property_serial(info);
        polling->SetHigh(android::base::GetBoolProperty(kProperty, false));
        uint32_t next;
        __system_property_wait(info, serial, &next, nullptr);
    }
}

std::optional<int> ReadSuspendState(int fd) {
    char buf[16] = {};
    if (lseek(fd, 0, SEEK_SET) < 0) return std::nullopt;
    ssize_t n = TEMP_FAILURE_RETRY(read(fd, buf, sizeof(buf) - 1));
    if (n <= 0) return std::nullopt;
    int state;
    if (!android::base::ParseInt(android::base::Trim(std::string(buf, n)), &state)) {
        return std::nullopt;
    }
    return state;
}

// Follows suspend_state: reading it arms the notification, poll() returns on the next change.
[[noreturn]] void WatchSuspendState(TouchPolling* polling) {
    android::base::unique_fd fd;
    while (true) {
        fd.reset(TEMP_FAILURE_RETRY(open(kSuspendStateNode, O_RDONLY | O_CLOEXEC)));
        if (fd >= 0) break;
        PLOG(WARNING) << "open " << kSuspendStateNode << ", retrying";
        std::this_thread::sleep_for(kNodeRetryInterval);
    }
    std::optional<int> last;
    while (true) {
        std::optional<int> state = ReadSuspendState(fd.get());
        if (!state.has_value()) {
            PLOG(ERROR) << "read " << kSuspendStateNode;
            std::this_thread::sleep_for(kNodeRetryInterval);
            continue;
        }
        if (*state == 0 && last.has_value() && state != last) {
            // Resumed: let the driver and touch_report finish, then look again, in case the
            // panel went off meanwhile.
            std::this_thread::sleep_for(kResumeSettleTime);
            state = ReadSuspendState(fd.get());
            if (!state.has_value()) continue;
        }
        if (state != last) {
            polling->SetResumed(*state == 0);
            last = state;
        }
        pollfd pfd{};
        pfd.fd = fd.get();
        pfd.events = POLLPRI | POLLERR;
        if (TEMP_FAILURE_RETRY(poll(&pfd, 1, -1)) < 0) {
            PLOG(ERROR) << "poll " << kSuspendStateNode;
            std::this_thread::sleep_for(kNodeRetryInterval);
        }
    }
}

}  // namespace

int main(int /* argc */, char** argv) {
    android::base::InitLogging(argv);
    TouchPolling polling;
    std::thread(WatchProperty, &polling).detach();
    WatchSuspendState(&polling);
}
