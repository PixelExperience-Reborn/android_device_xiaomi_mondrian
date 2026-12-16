/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// High touch polling rate of mondrian.
//
// goodix_core (stock OS3.0.8.0 vendor_dlkm) runs the controller in touch host processing (THP)
// mode: touch_report computes the touches from the frames of the controller. HyperOS raises the
// touch response through Touch_Game_Mode of /dev/xiaomi-touch (its touchfeature HAL, for the game
// mode of the MIUI framework): while THP is on, xiaomi_touch_dev_ioctl hands every mode below 1000
// to touch_report through its THP command queue (touch_thp_cmd, sysfs_notify), and touch_report
// switches to its game parameters ("game mode:%d"). THP and touch_report keep running.
//
// So "High" (persist.sys.pe.touch_high_polling_rate, set by Settings) is Touch_Game_Mode 1 and the
// 480 Hz report rate command of goodix_core (switch_report_rate: "0" 240 Hz, other values 480 Hz);
// "Standard" is Touch_Game_Mode 0 and 240 Hz.
//
// The controller is reset on every resume; xiaomi_touch announces the end of each resume on
// suspend_state (0, with sysfs_notify), so the choice is applied again at once and once more after
// the work that restores the touch modes has run. The report rate is sent with 240 Hz first, as the
// driver sends the command only when it differs from the last one it sent.

#include <fcntl.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/system_properties.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdint>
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
// Character device of xiaomi_touch (system 0664, rootdir/etc/init/touch_report.rc).
constexpr char kTouchDevice[] = "/dev/xiaomi-touch";

// xiaomi_touch_dev_ioctl: command 0 (set the current value of a mode) of type 'T', argument
// {touch id, mode, value} in a buffer of the 1024 bytes the driver copies (as fingerprint/).
constexpr unsigned long kSetCurValue = _IO('T', 0);
constexpr size_t kIoctlBufferWords = 1024 / sizeof(int32_t);
constexpr int32_t kTouchId = 0;
constexpr int32_t kTouchGameMode = 0;

// The resume work queues the work that restores the touch modes right before it reports the
// resume; the choice is applied again after it.
constexpr auto kResumeSettleTime = 300ms;
// The touch modules load early in boot; this service starts later, so the nodes are expected.
constexpr auto kNodeRetryInterval = 1s;

bool WriteNode(const char* node, const char* value) {
    if (android::base::WriteStringToFile(value, node)) return true;
    PLOG(ERROR) << "write " << value << " to " << node;
    return false;
}

bool SetGameMode(bool on) {
    android::base::unique_fd fd(TEMP_FAILURE_RETRY(open(kTouchDevice, O_RDWR | O_CLOEXEC)));
    if (fd < 0) {
        PLOG(ERROR) << "open " << kTouchDevice;
        return false;
    }
    int32_t request[kIoctlBufferWords] = {kTouchId, kTouchGameMode, on ? 1 : 0};
    if (ioctl(fd.get(), kSetCurValue, request) < 0) {
        PLOG(ERROR) << "Touch_Game_Mode " << on;
        return false;
    }
    return true;
}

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

    void Reapply(const char* reason) {
        std::lock_guard lock(mLock);
        ApplyLocked(reason);
    }

  private:
    // Talks to the controller only while it is awake; a choice made while it sleeps is applied
    // at the next resume.
    void ApplyLocked(const char* reason) {
        if (!mHigh.has_value() || !mResumed.value_or(false)) return;
        bool high = *mHigh;
        bool ok = SetGameMode(high);
        ok = WriteNode(kReportRateNode, "0") && ok;
        if (high) ok = WriteNode(kReportRateNode, "1") && ok;
        LOG(INFO) << "touch " << (high ? "game mode, 480 Hz" : "normal mode, 240 Hz") << " ("
                  << reason << (ok ? ")" : ", not fully applied)");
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
        if (state != last) {
            bool resumed = *state == 0;
            bool first = !last.has_value();
            polling->SetResumed(resumed);
            last = state;
            if (resumed && !first) {
                // Again once the touch modes are restored. A change meanwhile (the panel went
                // off) is handled from the top, as this read takes its notification.
                std::this_thread::sleep_for(kResumeSettleTime);
                if (ReadSuspendState(fd.get()) != 0) continue;
                polling->Reapply("resume, modes restored");
            }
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
