# SPDX-License-Identifier: Apache-2.0
#
# PixelExperience-Reborn Android 17: Xiaomi mondrian (POCO F5 Pro / Redmi K60).

$(call inherit-product, device/xiaomi/sm8450-common/common.mk)

# Proprietary files of the stock OS3.0.8.0 firmware.
$(call inherit-product, vendor/xiaomi/mondrian/mondrian-vendor.mk)

# Soong namespace of this tree (imported by the vendor build rules).
PRODUCT_SOONG_NAMESPACES += \
    device/xiaomi/mondrian

# odm ueventd rules: the display feature device of the fingerprint under the
# display (/dev/mi_display).
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/ueventd.odm.rc:$(TARGET_COPY_OUT_ODM)/etc/ueventd.rc

# Touch host processing: the stock touch_report daemon the THP mode of
# goodix_core needs (rootdir/etc/init/touch_report.rc).
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/init/touch_report.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/touch_report.rc

# High touch polling rate: touch/ applies the choice of Settings (Display > Refresh rate)
# to the report rate of goodix_core, 240 or 480 Hz.
PRODUCT_PACKAGES += \
    touch_polling

# Off-mode charging: an upright battery that fills with the charge, with a pulse rising
# while charging, drawn by the charger mode of the health HAL (charger/, 1440x3200).
PRODUCT_PACKAGES += \
    mondrian_charger_animation

# Screen resolution: Settings > Display > Screen resolution (packages/apps/ScreenResolution),
# WQHD+ or FHD+ through the forced display size of the window manager, with the density
# following it (config_densityFollowsForcedSize in FrameworksResMondrian). Its partial update
# switch is applied to the stock composer by display/; the panel declares partial update in
# the DTBO (tools/stock_kernel.py of sm8450-common).
PRODUCT_PACKAGES += \
    ScreenResolution \
    ScreenResolutionResMondrian \
    display_partial_update

# Always-on display: the stock display driver turns the panel black after the first suspend in
# doze unless it is given one of the two low power brightness levels of the panel. HyperOS does
# it in its always-on display app, here a service of display/ does.
PRODUCT_PACKAGES += \
    aod_brightness

# Memory: the watermark scale factor of the stock post_boot script for mondrian
# (rootdir/etc/init/init.mondrian.memory.rc).
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/init/init.mondrian.memory.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/init.mondrian.memory.rc

# Audio configuration of sku_cape (rootdir/etc/audio): the stock one without
# the MiSound effect; its Bluetooth module (hearing aids) is the AOSP one of
# sm8450-common instead of the Qualcomm Bluetooth audio HAL.
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/audio/sku_cape/audio_effects.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio/sku_cape/audio_effects.xml \
    device/xiaomi/mondrian/rootdir/etc/audio/sku_cape/audio_policy_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio/sku_cape/audio_policy_configuration.xml

# Audio policy engine (rootdir/etc/audio): the AOSP 17 default engine with its
# built-in product strategies written out and the HyperOS volume curves of this
# phone (vendor/etc/audio_policy_engine_*stream_volumes.xml, proprietary-files.txt).
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/audio/audio_policy_engine_configuration.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_engine_configuration.xml \
    device/xiaomi/mondrian/rootdir/etc/audio/audio_policy_engine_product_strategies.xml:$(TARGET_COPY_OUT_VENDOR)/etc/audio_policy_engine_product_strategies.xml

# Runtime resource overlays of mondrian (overlay/, odm): brightness and
# automatic brightness, 120 Hz, always-on display, the camera cutout and
# rounded corners of the 1440x3200 panel, the power profile, and the names of
# both models chosen by ro.boot.hwc (docs/OVERLAYS.md in sm8450-common).
PRODUCT_PACKAGES += \
    FrameworksResMondrian \
    FrameworksResMondrianGlobal \
    SettingsProviderResMondrian \
    SettingsProviderResMondrianCN \
    SettingsResMondrian \
    SystemUIResMondrian \
    WifiResMondrian \
    WifiResMondrianCN

# Dolby, the stock OS3.0.8.0 components (proprietary-files.txt): the Dolby Atmos
# (DAX3) effects of the audio HAL with the Dolby media service, the Dolby audio
# decoders (AC-3, E-AC-3, E-AC-3 JOC, AC-4) in the AOSP OMX service, which loads
# their plugin when ro.vendor.audio.dolby.dax.support is set (frameworks/av), and
# the Dolby Vision decoders of dolbycodec2, whose list Codec2 reads through
# media_codecs_c2.xml. The control is ours (dolby/): a persistent app that holds
# the Dolby effect, Settings > Sound > Dolby Atmos and a quick settings tile that
# is not in the default set.
PRODUCT_PACKAGES += \
    MondrianDolby \
    android.hardware.media.omx@1.0-service

PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/media_codecs_c2.xml:$(TARGET_COPY_OUT_VENDOR)/etc/media_codecs_c2.xml

# Kernel image: the stock GKI kernel taken from the OTA (see BoardConfig.mk).
PRODUCT_COPY_FILES += \
    vendor/xiaomi/mondrian/kernel/Image:kernel

# VINTF and the kernel: with device target-level 7, Android 17 takes the
# kernel FCM level from the GKI release (it refuses an explicit one), and
# 5.10.236-android12-9 gives level 6, for which the Android 17 framework
# matrices keep no kernel requirements. The stock kernel meets those of
# level 7 for 5.10 (LTS 5.10.107 or later, every config of kernel/configs
# t/android-5.10; tests/test_kernel_vintf.py checks it against the tree), so
# OTA packaging checks the HALs and not the kernel.
PRODUCT_OTA_ENFORCE_VINTF_KERNEL_REQUIREMENTS := false

# mondrian launched with Android 13 (stock ro.product.first_api_level=33).
PRODUCT_SHIPPING_API_LEVEL := 33

# Camera app: MIUI Camera 5.3 of the Xiaomi 12 (cupid) global firmware instead of
# AOSP Camera2 (miuicamera/README.md). The build reproduces the APK from the
# official OTA by SHA-256, applies the smali patches of miuicamera/patches and
# signs it with the platform certificate (vendor/xiaomi/mondrian/miuicamera);
# it runs as a privileged app of system_ext. The camera provider runs its HAL
# extension and algorithm engine (ro.hardware.camera, vendor.prop). The app
# loads the vendor algorithm libraries of its uses-native-library list
# (public.libraries.txt), holds the privileged permissions the cupid firmware
# grants it and uses hidden framework APIs. MiuiCameraOverlay gives it an
# adaptive launcher icon with a monochrome layer.
PRODUCT_PACKAGES += \
    MiuiCamera \
    MiuiCameraOverlay

PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/miuicamera/public.libraries.txt:$(TARGET_COPY_OUT_VENDOR)/etc/public.libraries.txt \
    device/xiaomi/mondrian/miuicamera/privapp-permissions-miuicamera.xml:$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/permissions/privapp-permissions-miuicamera.xml \
    device/xiaomi/mondrian/miuicamera/hiddenapi-miuicamera.xml:$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/sysconfig/hiddenapi-miuicamera.xml

# Face unlock: the face engine of the stock OS3.0.8.0 firmware (com.miui.face) with the face
# HAL that frameworks/base builds into FaceService for it (miuiface/README.md). The build
# reproduces the APK from the official OTA by SHA-256, adds the miui.* compat classes the
# engine reads and signs it with the platform certificate (vendor/xiaomi/mondrian/miuiface);
# it runs in the system uid, as on HyperOS. The overlay enables the HAL
# (config_faceMiuiEngine) and gives the engine's hints their texts.
PRODUCT_PACKAGES += \
    MiuiFace

# Hardware features of mondrian: the cameras and the sensors of the stock
# OS3.0.8.0 vendor (sku_cape) and face unlock with the front camera (miuiface),
# Android 17 definitions of frameworks/native.
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.biometrics.face.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.biometrics.face.xml \
    frameworks/native/data/etc/android.hardware.camera.flash-autofocus.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.flash-autofocus.xml \
    frameworks/native/data/etc/android.hardware.camera.front.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.front.xml \
    frameworks/native/data/etc/android.hardware.camera.full.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.full.xml \
    frameworks/native/data/etc/android.hardware.camera.raw.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.camera.raw.xml \
    frameworks/native/data/etc/android.hardware.fingerprint.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.fingerprint.xml \
    frameworks/native/data/etc/android.hardware.sensor.accelerometer.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.accelerometer.xml \
    frameworks/native/data/etc/android.hardware.sensor.compass.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.compass.xml \
    frameworks/native/data/etc/android.hardware.sensor.gyroscope.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.gyroscope.xml \
    frameworks/native/data/etc/android.hardware.sensor.light.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.light.xml \
    frameworks/native/data/etc/android.hardware.sensor.proximity.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.proximity.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepcounter.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.stepcounter.xml \
    frameworks/native/data/etc/android.hardware.sensor.stepdetector.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.sensor.stepdetector.xml

# NFC: the NXP SN chip on /dev/nq-nci (qcom,sn-nci) with the AOSP NXP AIDL HAL,
# the stock configuration and firmware (proprietary-files.txt). The HAL reads its
# RF configuration from /vendor/libnfc-nxp_RF.conf, not from /vendor/etc.
PRODUCT_PACKAGES += \
    android.hardware.nfc-service.nxp

PRODUCT_COPY_FILES += \
    vendor/xiaomi/mondrian/proprietary/vendor/etc/libnfc-nxp_RF.conf:$(TARGET_COPY_OUT_VENDOR)/libnfc-nxp_RF.conf \
    frameworks/native/data/etc/android.hardware.nfc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.xml \
    frameworks/native/data/etc/android.hardware.nfc.hce.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hce.xml \
    frameworks/native/data/etc/android.hardware.nfc.hcef.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.hcef.xml \
    frameworks/native/data/etc/android.hardware.nfc.uicc.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.uicc.xml \
    frameworks/native/data/etc/android.hardware.nfc.ese.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.nfc.ese.xml \
    frameworks/native/data/etc/android.hardware.se.omapi.ese.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.se.omapi.ese.xml \
    frameworks/native/data/etc/com.nxp.mifare.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/com.nxp.mifare.xml

# Consumer IR: the transmitter on the SPI bus of the stock ir-spi.ko (/dev/ir_spi),
# with the AIDL HAL of sm8450-common (ir/). The feature and the HAL go together:
# ConsumerIrService stops system_server on one without the other.
PRODUCT_PACKAGES += \
    android.hardware.ir-service.xiaomi

PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.consumerir.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.consumerir.xml

# Fingerprint under the display: the stock Goodix daemon (proprietary-files.txt) with
# its own rc, see rootdir/etc/init/vendor.mfp-daemon.rc, behind the AIDL fingerprint HAL
# of this tree (fingerprint/), which Android 17 needs to know the sensor: it drives the
# daemon and its FodEngine (local high brightness mode under the finger) and the
# fingerprint-on-display mode of the touch driver. The sensors sub-HAL of sensors/ lets
# SystemUI wake from doze on a finger on the sensor; hals.conf is the stock one plus it.
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/init/vendor.mfp-daemon.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/vendor.mfp-daemon.rc \
    device/xiaomi/mondrian/sensors/hals.conf:$(TARGET_COPY_OUT_VENDOR)/etc/sensors/hals.conf

PRODUCT_PACKAGES += \
    android.hardware.biometrics.fingerprint-service.mondrian \
    sensors.mondrian.udfps

# Vibrator: the stock HyperOS vibrator HAL (proprietary-files.txt, "Haptics"),
# AIDL vibrator 1 as IVibrator/vibratorfeature (vintf/manifest.xml), which the
# framework takes when no "default" instance is declared, as HyperOS does. It
# plays the predefined effects (click, tick, heavy click...) with the waveforms
# tuned for this motor and the calibration of the persist partition; the
# Qualcomm vibrator HAL of sm8450-common is not shipped.
PRODUCT_COPY_FILES += \
    device/xiaomi/mondrian/rootdir/etc/init/vendor.xiaomi.hardware.vibratorfeature.service.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/vendor.xiaomi.hardware.vibratorfeature.service.rc
