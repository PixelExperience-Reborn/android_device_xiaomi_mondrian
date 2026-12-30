/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// Panel brightness of the always-on display of mondrian.
//
// The panel (m11a) has two low power brightness levels for the always-on display, high (about
// 60 nit) and low (about 5 nit). The stock display driver does not choose one by itself: it
// keeps the level it was last given through /dev/mi_display/disp_feature. When the phone
// suspends with the display in doze, the driver puts the panel into its low power mode at that
// level (dsi_panel_set_lp2); when the phone resumes, the first commit takes the panel out of it
// again, also at that level (dsi_panel_set_nolp). Without a level that second command carries
// the brightness 0: the always-on display goes black after the first suspend, while the
// framework, the display HAL and the fingerprint sensor go on as if it were visible.
//
// HyperOS sets the level from its own always-on display app. Here this service does it: it
// follows the power mode of the panel (events of the same device), sets the level when the
// display enters doze, takes it back when the display is on again, and follows the
// xiaomi.sensor.aod sensor in between, with which the sensors DSP reports how bright the
// surroundings are.

#include <errno.h>
#include <fcntl.h>
#include <linux/ioctl.h>
#include <poll.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <algorithm>
#include <functional>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <aidl/android/frameworks/sensorservice/BnEventQueueCallback.h>
#include <aidl/android/frameworks/sensorservice/IEventQueue.h>
#include <aidl/android/frameworks/sensorservice/ISensorManager.h>
#include <aidl/android/hardware/sensors/Event.h>
#include <aidl/android/hardware/sensors/SensorInfo.h>
#include <android-base/logging.h>
#include <android-base/unique_fd.h>
#include <android/binder_auto_utils.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

namespace {

using ::aidl::android::frameworks::sensorservice::BnEventQueueCallback;
using ::aidl::android::frameworks::sensorservice::IEventQueue;
using ::aidl::android::frameworks::sensorservice::ISensorManager;
using ::aidl::android::hardware::sensors::Event;
using ::aidl::android::hardware::sensors::SensorInfo;

constexpr char kDevice[] = "/dev/mi_display/disp_feature";
constexpr char kSensorManager[] = "android.frameworks.sensorservice.ISensorManager/default";
constexpr char kSensorType[] = "xiaomi.sensor.aod";
// The sensor reports on change; the rate only has to be a valid one.
constexpr int32_t kSamplingPeriodUs = 20000;

// The interface of the device (mi_disp.h of the display driver).
constexpr int32_t kPrimaryDisplay = 0;

struct DozeBrightnessRequest {
    uint32_t flag;  // 0: the call returns when the command was sent to the panel
    uint32_t display;
    uint32_t level;
};

struct EventRequest {
    uint32_t flag;
    uint32_t display;
    uint32_t type;
};

struct EventHeader {
    int32_t display;
    uint32_t type;
    uint32_t length;  // with this header
};

static_assert(sizeof(DozeBrightnessRequest) == 12 && sizeof(EventRequest) == 12 &&
              sizeof(EventHeader) == 12);

constexpr unsigned long kSetDozeBrightness = _IOW('D', 0x02, DozeBrightnessRequest);
constexpr unsigned long kGetDozeBrightness = _IOR('D', 0x03, DozeBrightnessRequest);
constexpr unsigned long kRegisterEvent = _IOW('D', 0x07, EventRequest);

constexpr uint32_t kEventPower = 0;

enum PowerMode : uint32_t {
    kPowerOn = 0,
    kPowerLp1 = 1,  // doze
    kPowerLp2 = 2,  // doze while the phone is suspended
};

enum Level : uint32_t {
    kNormal = 0,  // no always-on display
    kHigh = 1,
    kLow = 2,
};

// The display feature device: its power events and the level of the panel.
class Panel {
  public:
    bool Open() {
        mDevice.reset(TEMP_FAILURE_RETRY(open(kDevice, O_RDWR | O_NONBLOCK | O_CLOEXEC)));
        if (!mDevice.ok()) {
            PLOG(ERROR) << "cannot open " << kDevice;
            return false;
        }
        EventRequest request = {.flag = 0, .display = kPrimaryDisplay, .type = kEventPower};
        if (ioctl(mDevice.get(), kRegisterEvent, &request) != 0) {
            PLOG(ERROR) << "cannot register for the power events of " << kDevice;
            return false;
        }
        return true;
    }

    // Waits for power events and sets the level for them. The last power mode, nothing on errors.
    std::optional<uint32_t> WaitForPowerMode() {
        while (true) {
            if (!HasEvent(-1)) return std::nullopt;
            // Events are read and handled in one go, so that HasEvent() of the other thread
            // misses none.
            std::lock_guard lock(mLock);
            std::vector<uint32_t> modes;
            if (!ReadPowerModes(&modes)) return std::nullopt;
            for (size_t i = 0; i < modes.size(); i++) {
                OnPowerModeLocked(modes[i], i + 1 == modes.size());
            }
            if (!modes.empty()) return modes.back();
        }
    }

    void SetDozeLevel(Level level) {
        std::lock_guard lock(mLock);
        if (level == mLevel) return;
        mLevel = level;
        if (mDoze) ApplyDozeLevelLocked();
    }

  private:
    void OnPowerModeLocked(uint32_t mode, bool last) {
        const bool doze = mode == kPowerLp1 || mode == kPowerLp2;
        if (doze) {
            // The driver drops the level itself when fingerprint authentication ends in doze, so
            // it is looked at again after every suspend.
            if (last && (!mDoze || Get() != mLevel)) ApplyDozeLevelLocked();
            // Left to the event that follows otherwise.
            mDoze = last || mDoze;
        } else {
            if (mode == kPowerOn) Set(kNormal);
            mDoze = false;
        }
    }

    // The driver sends a doze level to the panel in every power mode, and a panel which is on
    // would stay in its low power mode with it. The display may be turned on at any time, so:
    // kNormal sends nothing, but returns only after a power mode change which is going on, and
    // the event of that one is then there.
    void ApplyDozeLevelLocked() {
        Set(kNormal);
        if (HasEvent(0)) return;  // WaitForPowerMode() goes on from here
        Set(mLevel);
    }

    void Set(Level level) {
        DozeBrightnessRequest request = {.flag = 0, .display = kPrimaryDisplay, .level = level};
        if (ioctl(mDevice.get(), kSetDozeBrightness, &request) != 0) {
            PLOG(WARNING) << "cannot set the always-on display brightness " << level;
        }
    }

    std::optional<uint32_t> Get() {
        DozeBrightnessRequest request = {.flag = 0, .display = kPrimaryDisplay, .level = 0};
        if (ioctl(mDevice.get(), kGetDozeBrightness, &request) != 0) return std::nullopt;
        return request.level;
    }

    bool HasEvent(int timeoutMs) {
        pollfd fd = {.fd = mDevice.get(), .events = POLLIN, .revents = 0};
        return TEMP_FAILURE_RETRY(poll(&fd, 1, timeoutMs)) == 1;
    }

    bool ReadPowerModes(std::vector<uint32_t>* modes) {
        // The driver hands out as many events as fit, the last one possibly in part.
        ssize_t size = TEMP_FAILURE_RETRY(
                read(mDevice.get(), mBuffer + mFilled, sizeof(mBuffer) - mFilled));
        if (size < 0 && errno == EAGAIN) return true;
        if (size <= 0) {
            PLOG(ERROR) << "cannot read events of " << kDevice;
            return false;
        }
        mFilled += size;
        size_t used = 0;
        while (mFilled - used >= sizeof(EventHeader)) {
            EventHeader header;
            memcpy(&header, mBuffer + used, sizeof(header));
            if (header.length < sizeof(header) || header.length > sizeof(mBuffer)) {
                LOG(ERROR) << "unexpected event length " << header.length;
                return false;
            }
            if (mFilled - used < header.length) break;
            uint32_t mode;
            if (header.type == kEventPower && header.display == kPrimaryDisplay &&
                header.length >= sizeof(header) + sizeof(mode)) {
                memcpy(&mode, mBuffer + used + sizeof(header), sizeof(mode));
                modes->push_back(mode);
            }
            used += header.length;
        }
        mFilled -= used;
        memmove(mBuffer, mBuffer + used, mFilled);
        return true;
    }

    android::base::unique_fd mDevice;
    std::mutex mLock;
    uint8_t mBuffer[512];
    size_t mFilled = 0;
    bool mDoze = false;
    // High until the sensor says otherwise.
    Level mLevel = kHigh;
};

// xiaomi.sensor.aod through the sensor service, on while the display is in doze.
class SurroundingsSensor {
  public:
    explicit SurroundingsSensor(std::function<void(Level)> listener)
        : mListener(std::move(listener)) {}

    void Start() {
        if (mActive) return;
        // The second try is for a queue of a sensor service that has restarted since.
        for (int attempt = 0; attempt < 2; attempt++) {
            if (mQueue == nullptr && !Connect()) return;
            ndk::ScopedAStatus status = mQueue->enableSensor(mHandle, kSamplingPeriodUs, 0);
            if (status.isOk()) {
                mActive = true;
                return;
            }
            LOG(WARNING) << "cannot enable " << kSensorType << ": " << status.getDescription();
            mQueue = nullptr;
        }
    }

    void Stop() {
        if (!mActive) return;
        mActive = false;
        if (!mQueue->disableSensor(mHandle).isOk()) mQueue = nullptr;
    }

  private:
    class Callback : public BnEventQueueCallback {
      public:
        explicit Callback(std::function<void(Level)> listener) : mListener(std::move(listener)) {}

        ndk::ScopedAStatus onEvent(const Event& event) override {
            if (event.payload.getTag() == Event::EventPayload::data) {
                // The values HyperOS knows: 3 and 5 dark, 4 bright surroundings. 0 to 2 are about
                // something near the display and say nothing about the light.
                const int value = static_cast<int>(
                        event.payload.get<Event::EventPayload::data>().values[0]);
                if (value == 3 || value == 5) mListener(kLow);
                if (value == 4) mListener(kHigh);
            }
            return ndk::ScopedAStatus::ok();
        }

      private:
        const std::function<void(Level)> mListener;
    };

    // Does not wait for the sensor service: the level set without it is a usable one.
    bool Connect() {
        std::shared_ptr<ISensorManager> manager = ISensorManager::fromBinder(
                ndk::SpAIBinder(AServiceManager_checkService(kSensorManager)));
        if (manager == nullptr) {
            LOG(WARNING) << "no " << kSensorManager;
            return false;
        }
        std::vector<SensorInfo> sensors;
        ndk::ScopedAStatus status = manager->getSensorList(&sensors);
        auto sensor = std::find_if(sensors.begin(), sensors.end(), [](const SensorInfo& info) {
            return info.typeAsString == kSensorType &&
                   (info.flags & SensorInfo::SENSOR_FLAG_BITS_WAKE_UP) != 0;
        });
        if (!status.isOk() || sensor == sensors.end()) {
            LOG(WARNING) << "no wake-up " << kSensorType << " sensor";
            return false;
        }
        status = manager->createEventQueue(ndk::SharedRefBase::make<Callback>(mListener), &mQueue);
        if (!status.isOk() || mQueue == nullptr) {
            LOG(WARNING) << "cannot create a sensor event queue: " << status.getDescription();
            mQueue = nullptr;
            return false;
        }
        mHandle = sensor->sensorHandle;
        return true;
    }

    const std::function<void(Level)> mListener;
    std::shared_ptr<IEventQueue> mQueue;
    int32_t mHandle = 0;
    bool mActive = false;
};

}  // namespace

int main() {
    // For the events of the sensor.
    ABinderProcess_setThreadPoolMaxThreadCount(1);
    ABinderProcess_startThreadPool();

    static Panel panel;
    if (!panel.Open()) return 1;
    SurroundingsSensor sensor([](Level level) { panel.SetDozeLevel(level); });
    while (std::optional<uint32_t> mode = panel.WaitForPowerMode()) {
        if (mode == kPowerLp1 || mode == kPowerLp2) {
            sensor.Start();
        } else {
            sensor.Stop();
        }
    }
    // init starts the service again.
    return 1;
}
