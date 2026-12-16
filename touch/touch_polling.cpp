/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// High touch polling rate of mondrian.
//
// goodix_core (stock OS3.0.8.0 vendor_dlkm) runs the controller in touch host processing (THP)
// mode: the controller sends raw frames at its scan rate and touch_report computes the touches.
// The report rate command (switch_report_rate, "0" 240 Hz, other values 480 Hz) changes nothing
// there: the frames, and so the touches, stay at 240 Hz. The driver ties 480 Hz to the
// coordinate mode instead, where the controller computes the touches itself: its game mode work
// (Touch_Game_Mode of xiaomi_touch, skipped while THP is on) sends the game command and the report
// rate together, and it runs again from the stored modes after every resume.
//
// So "High" (persist.sys.pe.touch_high_polling_rate, set by Settings) is:
//  - touch_report stopped (vendor.pe.touch.host_processing=0, touch_polling.rc), as its idle and
//    baseline commands are THP commands;
//  - THP off through enable_touch_raw of xiaomi_touch ("0": goodix_htc_enable(0), raw frames off
//    and coordinates on); the touches, the gestures and the finger on the fingerprint sensor then
//    come from goodix_core itself;
//  - Touch_Game_Mode 1, and the report rate sent directly too.
// "Standard" undoes it in the reverse order and starts touch_report again.
//
// The controller is reset on every resume and starts again in THP mode, while the driver keeps
// expecting coordinates; xiaomi_touch announces the end of each resume on suspend_state (0, with
// sysfs_notify), so coordinates are asked for at once and again once the work that restores the
// touch modes has run. The report rate is sent with 240 Hz first, as the driver sends the command
// only when it differs from the last one it sent.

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
// touch_polling.rc stops touch_report on "0" and starts it on "1".
constexpr char kHostProcessingProperty[] = "vendor.pe.touch.host_processing";
// goodix_core: the "goodix_ts" platform device (id 0).
constexpr char kReportRateNode[] = "/sys/devices/platform/goodix_ts.0/switch_report_rate";
// xiaomi_touch: the touch_dev device of the "touch" class (/sys/class/touch/touch_dev).
constexpr char kTouchRawNode[] = "/sys/devices/virtual/touch/touch_dev/enable_touch_raw";
constexpr char kSuspendStateNode[] = "/sys/devices/virtual/touch/touch_dev/suspend_state";
// Character device of xiaomi_touch (system 0664, rootdir/etc/init/touch_report.rc).
constexpr char kTouchDevice[] = "/dev/xiaomi-touch";

// xiaomi_touch_dev_ioctl: command 0 (set the current value of a mode) of type 'T', argument
// {touch id, mode, value} in a buffer of the 1024 bytes the driver copies (as fingerprint/).
constexpr unsigned long kSetCurValue = _IO('T', 0);
constexpr size_t kIoctlBufferWords = 1024 / sizeof(int32_t);
constexpr int32_t kTouchId = 0;
constexpr int32_t kTouchGameMode = 0;

// init kills touch_report on the property change; its last commands are over by then.
constexpr auto kHostStopTime = 500ms;
// The game mode work of goodix_core is queued; it has to run while THP is still off.
constexpr auto kGameWorkTime = 100ms;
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

bool SetHostProcessing(bool on) {
    if (android::base::SetProperty(kHostProcessingProperty, on ? "1" : "0")) return true;
    LOG(ERROR) << "set " << kHostProcessingProperty << " to " << on;
    return false;
}

class TouchPolling {
  public:
    // touch_report runs unless this service stopped it before a restart.
    TouchPolling()
        : mHostProcessing(android::base::GetProperty(kHostProcessingProperty, "1") != "0") {}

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
        bool ok = *mHigh ? ApplyHighLocked() : ApplyStandardLocked();
        LOG(INFO) << "touch report rate " << (*mHigh ? "480 Hz, coordinates" : "240 Hz, THP")
                  << " (" << reason << (ok ? ")" : ", not applied)");
    }

    bool ApplyHighLocked() {
        if (mHostProcessing) {
            if (!SetHostProcessing(false)) return false;
            mHostProcessing = false;
            std::this_thread::sleep_for(kHostStopTime);
        }
        if (!WriteNode(kTouchRawNode, "0")) {
            // Without coordinates the touches need THP: back to Standard.
            RestoreHostProcessingLocked();
            return false;
        }
        if (!mGameMode) mGameMode = SetGameMode(true);
        bool ok = mGameMode;
        ok = WriteNode(kReportRateNode, "0") && ok;
        return WriteNode(kReportRateNode, "1") && ok;
    }

    bool ApplyStandardLocked() {
        bool ok = true;
        // Also after a restart of this service in the coordinate mode, when the driver may still
        // hold the game mode.
        if (mGameMode || !mHostProcessing) {
            if (SetGameMode(false)) {
                mGameMode = false;
            } else {
                ok = false;
            }
            std::this_thread::sleep_for(kGameWorkTime);
        }
        ok = WriteNode(kReportRateNode, "0") && ok;
        if (!mHostProcessing) ok = RestoreHostProcessingLocked() && ok;
        return ok;
    }

    bool RestoreHostProcessingLocked() {
        bool ok = WriteNode(kTouchRawNode, "1");
        if (SetHostProcessing(true)) {
            mHostProcessing = true;
        } else {
            ok = false;
        }
        return ok;
    }

    std::mutex mLock;
    std::optional<bool> mHigh;
    std::optional<bool> mResumed;
    bool mHostProcessing;
    bool mGameMode = false;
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
