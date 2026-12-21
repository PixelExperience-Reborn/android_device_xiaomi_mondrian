# MIUI Camera

mondrian uses MIUI Camera 5.3.001510.1 (`com.android.camera`) of the Xiaomi 12
(cupid) global firmware OS2.0.209.0.VLCMIXM, the camera app of the MIUI camera
trees for LineageOS-based ROMs, instead of AOSP Camera2. It runs on the camera
HAL of the stock OS3.0.8.0 vendor: `camera.xiaomi.so`, the MIVI algorithm engine
and the JNI libraries of the app (section "MIUI Camera" of
`../proprietary-files.txt`).

## Source

Nothing of the app is in git. `ota-source.json` pins the official full OTA
(its size and the SHA-256 of its payload metadata) and the SHA-256 of its
product image; `proprietary-files.txt` pins the APK. The build script
reproduces it with

    python3 device/xiaomi/sm8450-common/tools/extract_proprietary.py \
        --source device/xiaomi/mondrian/miuicamera/ota-source.json \
        --list device/xiaomi/mondrian/miuicamera/proprietary-files.txt=vendor/xiaomi/mondrian/miuicamera

which reads only the product partition of that OTA and refuses any other file.

## Build

`vendor/xiaomi/mondrian/miuicamera/Android.bp`:

- `MiuiCameraPatchedApk` (genrule): `miuicamera-patcher` (`tools/`) applies
  `patches/` to the DEX files of the pinned APK with google-smali
  (`smali-baksmali`, `android-smali`), by exact and unique context, and keeps
  every other entry of the APK as it is.
- `MiuiCamera` (android_app_import): the patched APK, signed with the platform
  certificate, privileged, in system_ext, overriding Camera2, without dexpreopt.

The patches:

| Patch | Change |
| --- | --- |
| 0001 | `ICustomCaptureResult` builds `CaptureResultExtras` with the readout timestamp (the 13-argument constructor of Android 17) |
| 0002 | the app takes its global configuration (no permission declaration through the MIUI Security app) |
| 0003 | the last shot opens in any gallery, not only MIUI Gallery |
| 0004 | review with `android.provider.action.REVIEW` |
| 0005 | the gallery starts as a new task |
| 0006 | the layout follows the live logical display metrics (forced resolution and density) instead of `persist.sys.miui_resolution` |

## System configuration

- `privapp-permissions-miuicamera.xml`, `hiddenapi-miuicamera.xml`,
  `public.libraries.txt` (`device.mk`).
- `ro.product.mod_device`, `ro.com.google.lens.oem_camera_package`,
  `ro.miui.notch` (`../product.prop`); `persist.vendor.camera.privapp.list`,
  `ro.hardware.camera` (`../vendor.prop`).
- `MiuiCameraOverlay`: the adaptive launcher icon with a monochrome layer.
