# sepolicy_port

Ports the vendor SELinux policy of the stock HyperOS OS3.0.8.0 (vendor version 31.0) to
this vendor version and writes it as sources in `sepolicy/hyperos`.

1. `port.py <stock vendor_sepolicy.cil> <dir> <out.cil> <report.json>` translates the
   stock CIL. `<dir>` holds the CIL files of a running build of this tree (plat, mapping,
   system_ext, product, plat_pub_versioned, vendor, odm, `map31.cil` and
   `map31compat.cil` from `/system/etc/selinux/mapping/31.0*.cil`). Platform names of
   31.0 go through the platform's own mapping; a type split since then keeps only its
   own name, except the app domains. Types the build already declares are skipped, and
   the stock rules listed in `neverallow_drops.txt` break Android 17 neverallows.
2. `emit.py` writes `hyperos.te`, `genfs_contexts` and the context files, leaving out
   entries the trees already have and the types and attributes their `.te` files declare.
   Run it again whenever a branch that adds one of the stock types or context entries is
   combined with this one: `tests/test_sepolicy_hyperos.py` fails until then.
   Its phone dir also needs `vendor_file_contexts`, `vendor_property_contexts`,
   `vendor_hwservice_contexts`, `vendor_service_contexts` and `vndservice_contexts` from
   `/vendor/etc/selinux` of the running build: they hold the entries of `system/sepolicy/vendor`,
   which the build rejects when written twice, and emit stops if one is missing
3. `te2cil.py` reads the TE back to CIL, and `compara.py` expands both into
   (source, target, class, permission) tuples: they must be identical. The CIL also has
   to compile with secilc with every neverallow check on.
4. `avc.py` reads the `avc: denied` lines of a log (`adb shell logcat -d -b all | grep "avc: *denied"`)
   and says which ones the policy of this tree would allow, relabeling objects with the
   genfs_contexts and file_contexts of sepolicy/hyperos. Run it on the first build to see what
   is left before taking `androidboot.selinux=permissive` out. It is an estimate, see its docstring.

## First build with the port

The port is not built with the Android toolchain and not tried on the device yet. Plan:

1. Build as a userdebug with `androidboot.selinux=permissive` as it is today
   (`sm8450-common/BoardConfigCommon.mk` sets it for every non user variant). Do not mix it
   with the other pending changes, so a failure points at the policy only.
2. The build itself is the first check: m4 + checkpolicy (rejects syntax, `*` and `~` outside
   neverallow, repeated declarations), checkfc (repeated or unknown types in the five context
   files) and `sepolicy_tests` (every platform neverallow). A failure there is fixed in
   `tools/sepolicy_port`, never by hand in `sepolicy/hyperos`, and the output regenerated.
3. After flashing, let the phone run a while (camera, calls, NFC, charging, Wi-Fi, Bluetooth),
   then take the denials: `adb shell logcat -d -b all | grep "avc: *denied" > avc.txt` and
   `adb shell dmesg | grep "avc: *denied"`.
4. `python3 tools/sepolicy_port/avc.py avc.txt <CIL files of that build> <its vendor_sepolicy.cil>
   sepolicy/hyperos`. In the new build the phone's vendor_sepolicy.cil already holds the port, so
   it goes where the combined CIL went before. What it leaves out is what to write by hand.
5. Rules found by hand go in `sepolicy/vendor` of this tree, not in `sepolicy/hyperos`, which
   `emit.py` rewrites. Known cases from the denials of build 20261204-0307 to decide with
   real logs: binder from `platform_app` (`vendor.qti.hardware.cacert.server`) to `vendor_cnd`
   (13), `rild` to `platform_app` (2), `radio` to `vendor_dpmd_vndr` (1), and `nfc` writing
   `/data/nfc/event_log.binpb` labeled `system_data_file` (platform file_contexts has no entry).
6. Repeat 3 to 5 until no denial of a service that matters is left, and only then remove
   `BOARD_BOOTCONFIG += androidboot.selinux=permissive` in a separate build, checking that the
   phone boots, charges, rings and takes photos while enforcing (`adb shell getenforce`).
7. If the MiuiCamera branches go in first, merge and regenerate with `emit.py` (tried in a
   copy: the merge is clean, two tests fail until it is regenerated, then all 7 pass).

Rules to cut when reviewing `hyperos.te`: the port gives 164 platform types extra attributes
that stock HyperOS had. Most are harmless (`vendor_service` on the `hal_*_service` types), but
`untrusted_app*` gain `vendor_hal_soter_client`, `vendor_hal_dspmanager_client`,
`hal_mlipay_client`, `hal_tidaservice_client` and `hal_otrpagent_client`, and `shell` gains
`vendor_hal_dspmanager_client`: third party apps can then reach those Xiaomi and Qualcomm HALs.
Stock needs it for Xiaomi Pay and similar; this ROM may not ship those HALs.

Measured on the expanded policy (current vendor policy of the phone against the same with the
port, access to types that already existed): `untrusted_app_29` gains 37 (class, permission)
entries and `shell` 34. The rest of what the port adds is access to the 960 types it declares.
What the apps gain: read of `sysfs_thermal` (`allow {domain -isolated_app} sysfs_thermal:file`,
a rule of stock), binder `call` and `transfer` to `hal_graphics_composer_default`, `rild` and
`vendor_dspservice`, `hwservice find` of `vendor_hal_dspmanager_hwservice`, and read of
`vendor_security_patch_level_prop`; `shell` also sets `bluetooth_prop`. The binder to `rild`
and the thermal read are the ones to look at before a user build.

`conf.py` wraps `hyperos.te` in a policy.conf (classes and MLS from `plat_sepolicy.cil`, the
names it uses from the CIL of a build and the trees' own `.te` files) so that checkpolicy
can compile it: `python3 tools/sepolicy_port/conf.py <CIL dir> <trees dir> policy.conf` and
`checkpolicy -M -c 30 -o out.bin policy.conf` (checkpolicy 3.12, built from the official
release). It found that `emit.py` wrote 2272 `typeattribute` lines before the declaration of
their type, which CIL accepts and checkpolicy does not; `emit.py` now writes declarations
first. It does not replace the Android build: m4, checkfc and `sepolicy_tests` stay for it.

The vendor file_contexts (those of the running build plus `sepolicy/hyperos/file_contexts`) also
pass `sefcontext_compile -p` against the policy secilc builds with the port (libselinux 3.12):
every context names a type of the policy, and a made up type fails it. It does not look for
repeated entries, which the tests and the port tools check

Treble checks done by hand on the expanded policy (in the spirit of `sepolicy_tests`): every
`/vendor` and `/odm` entry has `vendor_file_type`, no `/data/vendor` type is
`core_data_file_type`, the genfs types have `sysfs_type`, `proc_type` or `debugfs_type`, no
domain with its executable in `/vendor` is `coredomain`, and no hwservice uses a domain type.
Two findings, both from stock:
- `/data/(misc|vendor)/hbtp(/.*)?` also labeled the core `/data/misc/hbtp`. `emit.py` now
  keeps only `/data/vendor/hbtp`, and a test checks that an entry outside `/data/vendor`
  uses a `core_data_file_type` type, as `/data/uwb` of stock does.
- 9 properties the port declares (`vendor_wlan_logs_prop`, `vendor_boostfwk_*`,
  `vendor_miui_*`, `vendor_wlan_chip_prop`, `vendor_sensors_log_prop`...) are
  `system_public_property_type` as in stock. Moving them to `vendor_public_property_type`
  breaks the neverallow of `private/property.te:496` (a coredomain may not set a vendor
  property) because stock lets `system_app` set them, so they stay. If the build's tests reject
  a system property type declared by the vendor, drop the `set` rules of coredomains for them
  (the MIUI apps that use them are not in this ROM) and then move them.
