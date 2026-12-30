# SPDX-License-Identifier: Apache-2.0
# PixelExperience-Reborn AOSP 17 product for mondrian (POCO F5 Pro / Redmi K60).
# The name follows the PixelExperience convention aosp_<device>: the PE
# build tooling (breakfast, CUSTOM_BUILD, org.pixelexperience.device)
# derives the device codename from it.

# Media codecs are Codec2 only (stock and AOSP software components). Set
# before base_vendor.mk is imported (product makefiles are imported depth
# first, this one first): with shipping API level 33 it would install the AOSP
# OMX service, which has no components here and no VINTF entry, so it failed
# to register IOmx/IOmxStore at every boot.
TARGET_SUPPORTS_OMX_SERVICE := false

$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base_telephony.mk)

# Own device and common hardware configuration.
$(call inherit-product, device/xiaomi/mondrian/device.mk)

# PE product layer (vendor/aosp, not vendor/lineage). The boot animation
# resolution must be set before it is inherited: M11A panel is 1440x3200.
TARGET_BOOT_ANIMATION_RES := 1440
# Google apps (MindTheGapps, vendor/gapps), as every PE build ships them.
WITH_GMS := true
CUSTOM_MAINTAINER := LF5
$(call inherit-product, vendor/aosp/config/common_full_phone.mk)

PRODUCT_NAME := aosp_mondrian
PRODUCT_DEVICE := mondrian
PRODUCT_BRAND := POCO
PRODUCT_MANUFACTURER := Xiaomi
PRODUCT_MODEL := POCO F5 Pro

# The device goes by its stock product name, mondrian: aosp_mondrian is the name
# of the build target only. This one names the system partition, its fingerprint,
# ro.build.flavor and ro.build.description; BUILD_FINGERPRINT in BoardConfig.mk
# the fingerprints of the other partitions; product.prop the rest.
PRODUCT_SYSTEM_NAME := mondrian

# Used by vendor/aosp only for WITH_GMS=true builds.
PRODUCT_GMS_CLIENTID_BASE := android-xiaomi
