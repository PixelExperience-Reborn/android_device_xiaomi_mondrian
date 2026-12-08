/*
 * SPDX-FileCopyrightText: PixelExperience-Reborn
 * SPDX-License-Identifier: Apache-2.0
 */

#include "AuthToken.h"

#include <arpa/inet.h>
#include <endian.h>

#include <algorithm>
#include <cstring>

#include <hardware/hw_auth_token.h>

namespace aidl::android::hardware::biometrics::fingerprint {

using keymaster::HardwareAuthenticatorType;
using keymaster::HardwareAuthToken;

static_assert(sizeof(hw_auth_token_t) == 69, "fingerprint HIDL 2.1 takes a 69 byte token");

std::vector<uint8_t> toHidlAuthToken(const HardwareAuthToken& hat) {
    hw_auth_token_t token{};
    token.version = HW_AUTH_TOKEN_VERSION;
    token.challenge = hat.challenge;
    token.user_id = hat.userId;
    token.authenticator_id = hat.authenticatorId;
    token.authenticator_type = htonl(static_cast<uint32_t>(hat.authenticatorType));
    token.timestamp = htobe64(hat.timestamp.milliSeconds);
    std::memcpy(token.hmac, hat.mac.data(), std::min(hat.mac.size(), sizeof(token.hmac)));

    std::vector<uint8_t> bytes(sizeof(token));
    std::memcpy(bytes.data(), &token, sizeof(token));
    return bytes;
}

std::optional<HardwareAuthToken> fromHidlAuthToken(const std::vector<uint8_t>& bytes) {
    hw_auth_token_t token;
    if (bytes.size() != sizeof(token)) return std::nullopt;
    std::memcpy(&token, bytes.data(), sizeof(token));
    if (token.version != HW_AUTH_TOKEN_VERSION) return std::nullopt;

    HardwareAuthToken hat;
    hat.challenge = static_cast<int64_t>(token.challenge);
    hat.userId = static_cast<int64_t>(token.user_id);
    hat.authenticatorId = static_cast<int64_t>(token.authenticator_id);
    hat.authenticatorType = static_cast<HardwareAuthenticatorType>(ntohl(token.authenticator_type));
    hat.timestamp.milliSeconds = static_cast<int64_t>(be64toh(token.timestamp));
    hat.mac.assign(token.hmac, token.hmac + sizeof(token.hmac));
    return hat;
}

}  // namespace aidl::android::hardware::biometrics::fingerprint
