# System properties of mondrian

The `.prop` files are copied as they are, comments included, into the
`build.prop` of their partition, so they hold only one-line section headers.
The reasons for the values are here. They add to the platform files of
`device/xiaomi/sm8450-common` (see its `docs/PROPERTIES.md`); no key is in both.

## vendor.prop

From the stock OS3.0.8.0.VMNCNXM `vendor/build.prop`, keeping only what the
components this build ships (`proprietary-files.txt`) and AOSP read. Left out:
values the build system generates, MIUI features and their services (display
feature, MiSound, karaoke, haptic effects, charging policy, region and roaming
defaults), video VPP/FRC and FM radio. Of the Dolby properties only the DAX
one is kept: no stock vendor file reads the others.

- Fingerprint: the Goodix sensor under the display; location and size in
  1440x3200 panel pixels.
- Display: SurfaceFlinger values of the stock vendor for the M11A OLED panel.
- `debug.sf.auto_latch_unsignaled=1`: SurfaceFlinger takes a frame whose GPU work
  is still running when only that layer changes, and the display waits for the
  GPU. Without it a frame that is a little late waits for the next vsync. The
  stock file has `debug.sf.latch_unsignaled=1` (always take it) with
  `auto_latch_unsignaled=0`, for the Qualcomm SurfaceFlinger. The one of Android
  17 reads only `auto_latch_unsignaled`, and with 0 it never takes such a frame.
  So the first key is left out and the second is on, as by default in AOSP.
- `ro.vendor.audio.dolby.dax.support=true`: the AOSP OMX service loads the
  plugin of the Dolby decoders (frameworks/av OMXStore), and the Dolby control
  app shows itself only with it.
- `ro.hardware.camera=xiaomi`: the camera provider loads the HAL module
  `camera.xiaomi.so` (`hw_get_module("camera")`), as stock. It wraps
  `camera.qcom.so` and runs the MIVI algorithm engine of the HyperOS camera app.
- `ro.media.xml_variant.profiles=_cape`: the framework reads
  `media_profiles${ro.media.xml_variant.profiles}.xml` (frameworks/av
  MediaProfiles, default `_V1_0`). The stock `media_profiles_V1_0.xml` stops at
  1080p; the SM8475 (cape) file has the 2160p, 4kdci and 8kuhd profiles of the
  rear cameras, and the camera app offers 4K only if
  `CamcorderProfile.hasProfile(id, 2160P)` is true. `init.qti.media.sh` picks
  `_cape` for this SoC but copies it only to the codec variants; the value is
  fixed here because zygote preloads CamcorderProfile, which reads the file once.

## product.prop

- Device info (`org.pixelexperience.device.*`): specs on the Android version
  screen (packages/apps/Settings, PeFirmwareHeader) that the system cannot read
  from the hardware, the same on POCO F5 Pro and Redmi K60: display diagonal in
  inches, megapixels of the rear cameras and of the front one (OmniVision
  OV64B40 main, OV08D10 ultra wide, OV02B10 macro, OV16A1Q front), highest wired
  charging power in watts. Memory, storage, display resolution and refresh rate
  and the battery capacity of each model are read at runtime. The camera HAL
  gives the quad Bayer OV64B40 as 16 MP, its binned output.
- `debug.sf.disable_backpressure=1`: SurfaceFlinger keeps composing while the
  previous present fence is pending, as the stock product `build.prop` does on
  this command mode panel (frameworks/native brings the switch back, off by
  default).
- `ro.miui.notch=1`: the HyperOS camera app lays out its controls around the
  punch-hole camera, as stock.
- `ro.build.fingerprint`, `ro.product.name=mondrian`: the identity of the stock
  OS3.0.8.0 (Redmi K60), as apps and the stock vendor services expect it. The
  fingerprints of the partitions stay those of this build and differ in every
  build; Android recognizes an update by them. The build number is in
  `ro.build.version.incremental`.
- `ro.product.<partition>.name=mondrian`: the build system names every partition
  after the build target, `aosp_mondrian`. init reads the product partition
  last, so its values replace those of the other partitions. Stock telephony and
  the key attestation read the one of vendor. The name of the product partition
  itself cannot be set twice in one file and stays; neither the framework nor
  the stock vendor files read it.
- `ro.product.mod_device=mondrian_global`: the global configuration of the
  camera app (`miuicamera/README.md`).
- `ro.com.google.lens.oem_camera_package`: Google Lens opens the camera app of
  this device.
- `persist.vendor.camera.privapp.list=com.android.camera`: the Qualcomm camera
  HAL treats the apps of this list as its privileged clients. It is here, as in
  the stock system `build.prop`, and not in `vendor.prop`: its label
  (`vendor_persist_camera_prop` of device/qcom/sepolicy) is a system property
  that vendor_init may not set, while init, which loads this file, sets every
  property.
