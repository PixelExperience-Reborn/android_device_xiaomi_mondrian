# Face unlock

mondrian unlocks with the face engine of its stock HyperOS firmware
OS3.0.8.0.VMNCNXM: `com.miui.face` 1.44.0-A140031 (`product/app/Biometric`),
the app that runs face unlock on HyperOS. It works with the front camera: the
engine opens it through the Android camera API and matches the frames with the
SenseTime face library of the APK on the GPU (OpenCL).

On HyperOS the framework drives the engine through its binder service
`miui.face.FaceService`. Android 17 has no HyperOS framework, so
`frameworks/base` builds a face HAL for the engine into `FaceService`
(`services/core/java/com/android/server/biometrics/sensors/face/miui`):

- `MiuiFaceHal` is the `IFace` instance `miui`, which `AuthService` registers
  when `config_faceMiuiEngine` is true and the engine is installed; it waits for
  the engine's service and reports a convenience sensor (keyguard only, not
  BiometricPrompt or Keystore: the front camera is no secure hardware).
- `MiuiFaceSession` maps the face AIDL session to the engine's calls:
  enrollment with the preview surface of Settings, authentication, removal,
  enumeration, lockout (5 failures: 30 s; 20: until the screen lock is used),
  challenges and authenticator ids (`MiuiFaceStore`).
- `MiuiFaceCodes` maps the engine's hints and errors to the HAL's; those
  Android has no message for are the vendor codes whose texts the framework
  overlay sets (`face_acquired_vendor`, `face_error_vendor`, English and
  Russian).

Settings enrolls with it and SystemUI unlocks with it as with any face HAL.

## Source

Nothing of the engine is in git. `proprietary-files.txt` pins the APK by its
SHA-256 in the official OTA of `sm8450-common/proprietary/ota-source.json`;
the build script reproduces it with

    python3 device/xiaomi/sm8450-common/tools/extract_proprietary.py \
        --source device/xiaomi/sm8450-common/proprietary/ota-source.json \
        --list device/xiaomi/mondrian/miuiface/proprietary-files.txt=vendor/xiaomi/mondrian/miuiface

which reads the product partition and refuses any other file.

## Build

`vendor/xiaomi/mondrian/miuiface/Android.bp`:

- `MiuiFacePackedApk` (genrule): `miuiface-packer` (`tools/pack_miuiface.py`)
  assembles `compat/` with google-smali (`android-smali`) into `classes2.dex`
  and adds it to the pinned APK. The engine reads a few members of the HyperOS
  framework classes `miui.os.Build` (device name, phone, global edition) and
  `miui.util.FeatureParser` (the regions with face unlock: all); the tool
  checks that `compat/` defines every `miui.*` class, field and method that
  the engine's `classes.dex` references, and nothing of the engine itself.
  The engine's DEX, resources and native libraries stay as they are.
- `MiuiFace` (android_app_import): the APK, signed with the platform
  certificate (the engine runs in the system uid, as on HyperOS), in
  system_ext, without dexpreopt. Its native libraries stay stored in the APK
  (`extractNativeLibs="false"`).

## System configuration

- `device.mk`: the `MiuiFace` package and the `android.hardware.biometrics.face`
  feature.
- `overlay/FrameworksResMondrian`: `config_faceMiuiEngine`, the vendor
  message texts and `config_faceUnlockCameraPackage` (`com.miui.face`). The
  engine opens the front camera with its package name, so cameraserver notes
  the camera app op for it; HyperOS shows no camera privacy indicator for face
  unlock, and with this config neither does Android 17 (the indicator and the
  privacy dialog leave the engine out, as they leave out the system; apps using
  the camera still show).
- `overlay/SystemUIResMondrian`: `config_keyguardLockIconOnTop`, the padlock at
  the top of the lock screen as on HyperOS: closed while locked, open once face
  unlock recognizes the face, breathing while it looks for one and shaking when
  the face is not recognized. The fingerprint icon stays at the sensor.
- `overlay/SettingsResMondrian`: the enrollment screen of Settings gives the
  engine its preview surface (640x480) instead of opening the front camera,
  which the engine holds (`config_face_enroll_sensor_draws_preview`); no
  "Require eyes to be open" (the 2D engine has no attention detection) and the
  "less secure" note of a convenience biometric.
- SELinux (`sepolicy/system_ext/private`): the engine (system_app) registers
  `miui.face.FaceService` (`miui_face_service`), system_server finds it.
- The engine loads `libOpenCL.so` of the vendor through its uses-native-library
  list (`../miuicamera/public.libraries.txt`).
- Face templates stay in the engine's credential-encrypted app data; the
  engine starts after the first unlock, when face unlock becomes possible.
