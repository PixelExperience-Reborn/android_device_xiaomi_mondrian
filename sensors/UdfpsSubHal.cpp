/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

// A sensors sub-HAL (multihal 2.1) with one sensor: a finger on the fingerprint sensor under the
// display. SystemUI listens to it while the device dozes (config_dozeUdfpsLongPressSensorType):
// the event wakes the display into a pulse and starts the fingerprint capture, so that a finger
// on the sensor unlocks with the always-on display and with the display off, as on HyperOS.
//
// The source is the touch driver: with its fingerprint-on-display mode on (the fingerprint HAL
// turns it on for an operation), goodix_core reports the finger on the sensor area also while
// the touch panel is suspended, through update_fod_press_status of xiaomi_touch, which sets
// /sys/class/touch/touch_dev/fod_press_status and notifies pollers (sysfs_notify).

#define LOG_TAG "sensors.mondrian.udfps"

#include <fcntl.h>
#include <poll.h>
#include <sys/eventfd.h>
#include <unistd.h>

#include <algorithm>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/properties.h>
#include <android-base/strings.h>
#include <android-base/unique_fd.h>
#include <utils/SystemClock.h>

#include "V2_1/SubHal.h"

namespace android::hardware::sensors::V2_1::implementation {

namespace {

using ::android::base::GetProperty;
using ::android::base::ParseInt;
using ::android::base::Split;
using ::android::base::unique_fd;
using ::android::hardware::hidl_handle;
using ::android::hardware::hidl_string;
using ::android::hardware::hidl_vec;
using ::android::hardware::Return;
using ::android::hardware::Void;
using V1_0::OperationMode;
using V1_0::RateLevel;
using V1_0::Result;
using V1_0::SensorFlagBits;
using V1_0::SharedMemInfo;

constexpr char kFodPressStatus[] = "/sys/class/touch/touch_dev/fod_press_status";

constexpr int32_t kHandle = 1;
// config_dozeUdfpsLongPressSensorType of the framework overlay.
constexpr char kStringType[] = "org.pixelexperience.sensor.udfps";
constexpr SensorType kType =
        static_cast<SensorType>(static_cast<int32_t>(SensorType::DEVICE_PRIVATE_BASE) + 0xf0d);

// The sensor area of the stock firmware (vendor.prop, also read by mfp-daemon and the
// fingerprint HAL): top left corner and size in pixels of the 1440x3200 panel.
constexpr char kLocationProp[] = "persist.vendor.sys.fp.fod.location.X_Y";
constexpr char kSizeProp[] = "persist.vendor.sys.fp.fod.size.width_height";

bool parsePair(const std::string& value, int32_t* first, int32_t* second) {
    const auto fields = Split(value, ",");
    int32_t a;
    int32_t b;
    if (fields.size() != 2 || !ParseInt(fields[0], &a, 0) || !ParseInt(fields[1], &b, 1)) {
        return false;
    }
    *first = a;
    *second = b;
    return true;
}

class UdfpsSubHal : public ISensorsSubHal {
  public:
    UdfpsSubHal() {
        int32_t left = 596;
        int32_t top = 2758;
        int32_t width = 248;
        int32_t height = 248;
        parsePair(GetProperty(kLocationProp, ""), &left, &top);
        parsePair(GetProperty(kSizeProp, ""), &width, &height);
        mX = static_cast<float>(left + width / 2);
        mY = static_cast<float>(top + height / 2);
        mSize = static_cast<float>(std::min(width, height));

        mWakeFd.reset(eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK));
        if (mWakeFd < 0) PLOG(ERROR) << "eventfd";
        mThread = std::thread(&UdfpsSubHal::pollLoop, this);
    }

    ~UdfpsSubHal() override {
        {
            std::lock_guard lock(mLock);
            mExit = true;
        }
        wake();
        if (mThread.joinable()) mThread.join();
    }

    Return<void> getSensorsList_2_1(getSensorsList_2_1_cb cb) override {
        SensorInfo info;
        info.sensorHandle = kHandle;
        info.name = "UDFPS finger down";
        info.vendor = "PixelExperience-Reborn";
        info.version = 1;
        info.type = kType;
        info.typeAsString = kStringType;
        info.maxRange = 3200.0f;  // panel coordinates
        info.resolution = 1.0f;
        info.power = 0.0f;  // the touch panel scans anyway
        info.minDelay = -1;  // one-shot
        info.fifoReservedEventCount = 0;
        info.fifoMaxEventCount = 0;
        info.requiredPermission = "";
        info.maxDelay = 0;
        info.flags = static_cast<uint32_t>(SensorFlagBits::WAKE_UP) |
                     static_cast<uint32_t>(SensorFlagBits::ONE_SHOT_MODE);
        cb(hidl_vec<SensorInfo>{info});
        return Void();
    }

    Return<Result> setOperationMode(OperationMode mode) override {
        return mode == OperationMode::NORMAL ? Result::OK : Result::BAD_VALUE;
    }

    Return<Result> activate(int32_t handle, bool enabled) override {
        if (handle != kHandle) return Result::BAD_VALUE;
        {
            std::lock_guard lock(mLock);
            if (mActive == enabled) return Result::OK;
            mActive = enabled;
        }
        LOG(DEBUG) << (enabled ? "activated" : "deactivated");
        wake();
        return Result::OK;
    }

    Return<Result> batch(int32_t handle, int64_t, int64_t) override {
        return handle == kHandle ? Result::OK : Result::BAD_VALUE;
    }

    // A one-shot sensor has nothing to flush.
    Return<Result> flush(int32_t) override { return Result::BAD_VALUE; }

    Return<Result> injectSensorData_2_1(const Event&) override {
        return Result::INVALID_OPERATION;
    }

    Return<void> registerDirectChannel(const SharedMemInfo&,
                                       registerDirectChannel_cb cb) override {
        cb(Result::INVALID_OPERATION, -1);
        return Void();
    }

    Return<Result> unregisterDirectChannel(int32_t) override { return Result::INVALID_OPERATION; }

    Return<void> configDirectReport(int32_t, int32_t, RateLevel, configDirectReport_cb cb) override {
        cb(Result::INVALID_OPERATION, 0);
        return Void();
    }

    Return<void> debug(const hidl_handle& fd, const hidl_vec<hidl_string>&) override {
        if (fd.getNativeHandle() == nullptr || fd->numFds < 1) return Void();
        std::lock_guard lock(mLock);
        dprintf(fd->data[0], "%s: active %d, sensor at %.0f,%.0f, %u events\n", getName().c_str(),
                mActive, mX, mY, mEvents);
        return Void();
    }

    const std::string getName() override { return "mondrian UDFPS"; }

    Return<Result> initialize(const sp<IHalProxyCallback>& callback) override {
        {
            std::lock_guard lock(mLock);
            mCallback = callback;
            mActive = false;
        }
        wake();
        return Result::OK;
    }

  private:
    void wake() {
        if (mWakeFd < 0) return;
        const uint64_t one = 1;
        if (write(mWakeFd.get(), &one, sizeof(one)) < 0 && errno != EAGAIN) PLOG(ERROR) << "wake";
    }

    // The value of the node: 1 while a finger is on the sensor area, 0 otherwise. Reading also
    // re-arms the sysfs notification.
    static int readPressed(int fd) {
        char buf[8] = {};
        const ssize_t n = pread(fd, buf, sizeof(buf) - 1, 0);
        if (n <= 0) return -1;
        int32_t value;
        return ParseInt(::android::base::Trim(buf), &value) ? value : -1;
    }

    void pollLoop() {
        unique_fd node;
        while (true) {
            {
                std::unique_lock lock(mLock);
                if (mExit) return;
            }
            if (node < 0) {
                node.reset(open(kFodPressStatus, O_RDONLY | O_CLOEXEC));
                if (node < 0) {
                    PLOG(ERROR) << "open " << kFodPressStatus;
                    // The touch driver loads late in rare cases: try again a little later.
                    std::unique_lock lock(mLock);
                    mCond.wait_for(lock, std::chrono::seconds(5), [this] { return mExit; });
                    continue;
                }
                readPressed(node.get());
            }

            pollfd fds[2] = {
                    {.fd = node.get(), .events = POLLPRI | POLLERR},
                    {.fd = mWakeFd.get(), .events = POLLIN},
            };
            // The node is read after each of its notifications, active or not, so that a press
            // from before an activation does not report later.
            const int ret = poll(fds, 2, -1);
            if (ret < 0) {
                if (errno == EINTR) continue;
                PLOG(ERROR) << "poll";
                return;
            }
            if (fds[1].revents & POLLIN) {
                uint64_t count;
                if (read(mWakeFd.get(), &count, sizeof(count)) < 0 && errno != EAGAIN) {
                    PLOG(ERROR) << "read wake";
                }
            }
            if (fds[0].revents & (POLLPRI | POLLERR)) {
                if (readPressed(node.get()) == 1) report();
            }
        }
    }

    void report() {
        sp<IHalProxyCallback> callback;
        {
            std::lock_guard lock(mLock);
            // One-shot: it fires once and deactivates itself.
            if (!mActive || mCallback == nullptr) return;
            mActive = false;
            callback = mCallback;
            ++mEvents;
        }
        Event event;
        event.timestamp = ::android::elapsedRealtimeNano();
        event.sensorHandle = kHandle;
        event.sensorType = kType;
        // As DozeTriggers reads it: x, y, unused, major, minor of the touch.
        for (size_t i = 0; i < 16; ++i) event.u.data[i] = 0.0f;
        event.u.data[0] = mX;
        event.u.data[1] = mY;
        event.u.data[3] = mSize;
        event.u.data[4] = mSize;
        LOG(INFO) << "Finger on the sensor";
        callback->postEvents(std::vector<Event>{event},
                             callback->createScopedWakelock(true /* lock */));
    }

    float mX = 0.0f;
    float mY = 0.0f;
    float mSize = 0.0f;

    std::mutex mLock;
    std::condition_variable mCond;
    sp<IHalProxyCallback> mCallback;
    bool mActive = false;
    bool mExit = false;
    uint32_t mEvents = 0;

    unique_fd mWakeFd;
    std::thread mThread;
};

}  // namespace

}  // namespace android::hardware::sensors::V2_1::implementation

using ::android::hardware::sensors::V2_1::implementation::ISensorsSubHal;
using ::android::hardware::sensors::V2_1::implementation::UdfpsSubHal;

ISensorsSubHal* sensorsHalGetSubHal_2_1(uint32_t* version) {
    static UdfpsSubHal subHal;
    *version = SUB_HAL_2_1_VERSION;
    return &subHal;
}
