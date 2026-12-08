/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#pragma once

#include <cstdint>
#include <optional>
#include <vector>

#include <aidl/android/hardware/keymaster/HardwareAuthToken.h>

namespace aidl::android::hardware::biometrics::fingerprint {

// The HardwareAuthToken of the framework as the packed hw_auth_token_t of
// hardware/hw_auth_token.h that fingerprint HIDL 2.1 takes (69 bytes, the authenticator type
// and the timestamp in network byte order).
std::vector<uint8_t> toHidlAuthToken(const keymaster::HardwareAuthToken& hat);

// The other way, for the token mfp-daemon reports with an accepted finger. std::nullopt if it
// is not a hw_auth_token_t of version 0.
std::optional<keymaster::HardwareAuthToken> fromHidlAuthToken(const std::vector<uint8_t>& token);

}  // namespace aidl::android::hardware::biometrics::fingerprint
