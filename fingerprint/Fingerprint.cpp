/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#define LOG_TAG "android.hardware.biometrics.fingerprint-service.mondrian"

#include "Fingerprint.h"

#include <algorithm>

#include <android-base/logging.h>
#include <android-base/parseint.h>
#include <android-base/properties.h>
#include <android-base/strings.h>

namespace aidl::android::hardware::biometrics::fingerprint {

namespace {

using ::android::base::GetProperty;
using ::android::base::ParseInt;
using ::android::base::Split;
using common::ComponentInfo;
using common::SensorStrength;

constexpr int32_t kSensorId = 0;
// The default of the framework and of the stock Settings.
constexpr int32_t kMaxEnrollmentsPerUser = 5;
// Enough for the operations of one session in a row.
constexpr size_t kWorkerQueueSize = 16;

// The sensor area of the stock firmware (vendor.prop): the top left corner and the size of the
// sensor in pixels of the 1440x3200 panel, which mfp-daemon reads as well.
constexpr char kLocationProp[] = "persist.vendor.sys.fp.fod.location.X_Y";
constexpr char kSizeProp[] = "persist.vendor.sys.fp.fod.size.width_height";
constexpr int32_t kDefaultLeft = 596;
constexpr int32_t kDefaultTop = 2758;
constexpr int32_t kDefaultSize = 248;
// Set by mfp-daemon to the sensor it found, e.g. goodix_fod.
constexpr char kVendorProp[] = "persist.vendor.sys.fp.vendor";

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

SensorLocation sensorLocation() {
    int32_t left = kDefaultLeft;
    int32_t top = kDefaultTop;
    int32_t width = kDefaultSize;
    int32_t height = kDefaultSize;
    if (!parsePair(GetProperty(kLocationProp, ""), &left, &top)) {
        LOG(WARNING) << "No valid " << kLocationProp << ", using the stock location";
    }
    if (!parsePair(GetProperty(kSizeProp, ""), &width, &height)) {
        LOG(WARNING) << "No valid " << kSizeProp << ", using the stock size";
    }

    SensorLocation location;
    location.sensorLocationX = left + width / 2;
    location.sensorLocationY = top + height / 2;
    location.sensorRadius = std::min(width, height) / 2;
    location.display = "";  // the built-in display
    location.sensorShape = SensorShape::CIRCLE;
    location::UnderDisplayLocation underDisplay;
    underDisplay.sensorLocationXPixels = location.sensorLocationX;
    underDisplay.sensorLocationYPixels = location.sensorLocationY;
    underDisplay.sensorRadiusPixels = location.sensorRadius;
    location.sensorLocationData =
            SensorLocationData::make<SensorLocationData::underDisplayLocation>(underDisplay);
    return location;
}

}  // namespace

Fingerprint::Fingerprint()
    : mDaemon(std::make_shared<MfpDaemon>()),
      mFodTouch(std::make_shared<FodTouch>()),
      mWorker(kWorkerQueueSize) {
    // No operation runs yet: no finger is to be reported.
    mFodTouch->set(false);
}

ndk::ScopedAStatus Fingerprint::getSensorProps(std::vector<SensorProps>* out) {
    ComponentInfo sensor;
    sensor.componentId = "fingerprintSensor";
    sensor.hardwareVersion = GetProperty(kVendorProp, "goodix_fod");
    ComponentInfo matcher;
    matcher.componentId = "matchingAlgorithm";
    matcher.softwareVersion = "mfp-daemon";

    SensorProps props;
    props.commonProps.sensorId = kSensorId;
    props.commonProps.sensorStrength = SensorStrength::STRONG;
    props.commonProps.maxEnrollmentsPerUser = kMaxEnrollmentsPerUser;
    props.commonProps.componentInfo = {sensor, matcher};
    props.sensorType = FingerprintSensorType::UNDER_DISPLAY_OPTICAL;
    props.sensorLocations = {sensorLocation()};
    props.supportsNavigationGestures = false;
    props.supportsDetectInteraction = true;
    // SystemUI keeps the UDFPS UI and its touch handling; the daemon gets the finger from the
    // touch driver and lights the sensor area itself (local high brightness mode of the panel).
    props.halHandlesDisplayTouches = false;
    props.halControlsIllumination = true;

    const SensorLocation& l = props.sensorLocations[0];
    LOG(INFO) << "Sensor at " << l.sensorLocationX << "," << l.sensorLocationY << " radius "
              << l.sensorRadius;
    *out = {props};
    return ndk::ScopedAStatus::ok();
}

ndk::ScopedAStatus Fingerprint::createSession(int32_t sensorId, int32_t userId,
                                              const std::shared_ptr<ISessionCallback>& cb,
                                              std::shared_ptr<ISession>* out) {
    if (sensorId != kSensorId || cb == nullptr) {
        return ndk::ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
    }
    std::lock_guard lock(mLock);
    if (mSession != nullptr && !mSession->isClosed()) {
        LOG(WARNING) << "createSession for user " << userId << " with a session still open";
    }
    mSession = ndk::SharedRefBase::make<Session>(sensorId, userId, cb, mDaemon, mFodTouch,
                                                 &mWorker);
    mDaemon->setListener(mSession);
    mSession->init();
    LOG(INFO) << "Session for user " << userId;
    *out = mSession;
    return ndk::ScopedAStatus::ok();
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
