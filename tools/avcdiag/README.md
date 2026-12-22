# SELinux denials of the device

`pe_avc_diag.sh` collects, in one run on the phone as root (a few seconds), the
SELinux denials and the related problems of the current boot, for the policy of
the device trees (`sepolicy/` here and in sm8450-common) and of the Qualcomm
policy:

```
su -c "sh pe_avc_diag.sh"
```

Run it a few minutes after a boot in which the features to check were used
(camera, calls, Wi-Fi, Bluetooth, fingerprint, NFC, charging, Dolby, screen
modes). It only reads the state.

The report, `/sdcard/Download/pe_avc_diag/pe_avc_diag_<date>_<time>.txt` (a new
file on every run), holds:

- the build, the SELinux mode now and on the boot command line, the loaded
  policy, how many denials were seen and how many were blocked (enforcing), and
  whether the kernel dropped audit messages;
- the unique denials of this boot with their count: permissions, source and
  target types, class, object, device, process, permissive;
- the same as allow rules, merged per source, target and class, with the ones
  that were blocked marked (to check against the policy, never to copy blindly);
- the problems of init, SELinux and the service managers of this boot;
- the native processes that crashed;
- the denials of the previous boot, from the kernel log kept in pstore.

Sources: `dmesg`, all the logcat buffers, and on userdebug and eng the logcat of
the whole boot and the previous kernel log that
`sm8450-common/rootdir/etc/init/debug/pe_bootlog.rc` keeps in
`/metadata/pe_bootlog`.

Personal data stays out of the report. A denial keeps the SELinux types, the
class and the permissions, and its object only for system objects: services,
HAL interfaces, properties, devices and system files. The process name of an
app is never written, nor file names of app or user data or names that look like
an app package. E-mail addresses, phone numbers, MAC addresses and long numbers
are masked in the whole report.
