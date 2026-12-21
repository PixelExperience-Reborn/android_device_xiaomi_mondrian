# Diagnostics of the Google services

`pe_gms_diag.sh` collects, in one run on the phone (as root, screen on and
unlocked, about four minutes), what is needed to find why Google apps stop
working:

- the build identity of every partition, the boot and SELinux state, the
  Google properties, root and modules (names only);
- the Google packages: versions, signatures, flags, permissions not granted,
  the GMS APEX, disabled packages;
- KeyMint, keystore and TEE state and a real hardware key attestation
  (`PeGmsAttest.smali`, run with `app_process`): the certificate chain up to
  the root, the attestation extension, and whether KeyMint accepts the device
  properties. Its two temporary keys are always deleted: before and after the
  checks, in a separate cleanup run and again when the script exits;
- the Google registration state before and after a forced check-in: a salted
  SHA-256 of the full GSF ID and of the check-in id (plus the last four digits
  of the GSF ID), whether both ids match, the data inode and install times of
  GSF, GMS and the Play Store, the number values of the check-in and
  compliance preferences, the compliance flags of Gservices;
- a launch check of the Play Store, Photos, the Google app and Chrome, before
  and after the check-in, with the result of each one (blocked by Google as
  not certified, crash, ANR, opened, closed) and its log;
- the SELinux denials and the relevant logs.

Every run writes a new report, `/sdcard/Download/pe_gms_diag/pe_gms_diag_<date>_<time>.txt`,
and appends one line of hashed identifiers to `history.txt` in the same folder,
so runs before and after a firmware update can be compared without relying on
file times.

Personal data is masked: e-mail addresses and account names, authorization
tokens, cookies, passwords and other secrets, phone numbers in the usual
formats, IMEI and other long numbers, MAC addresses, serial numbers. The GSF ID
and the check-in id are never written in full.

The embedded `classes.dex` is `PeGmsAttest.smali` assembled with google-smali
(`smali assemble --api 30`).
