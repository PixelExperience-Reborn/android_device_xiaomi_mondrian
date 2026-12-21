# Diagnostics of the Google services

`pe_gms_diag.sh` collects, in one run on the phone (as root), what is needed to
find why Google apps stop working: the build identity of every partition, the
boot and SELinux state, the Google packages (versions, signatures, flags, the
age of their data, so whether the GSF registration survived an update), the
privileged permissions, KeyMint/keystore/TEE state, a real hardware key
attestation (`PeGmsAttest.smali`: one temporary key, deleted afterwards), the
SELinux denials and the relevant logs. It opens the Play Store once and asks
Google Play services for a check-in to reproduce the problem.

E-mail addresses, IMEI-like numbers, account ids and phone numbers are masked;
the GSF ID shows its last four digits only. The output is
`/sdcard/Download/pe_gms_diag.txt`.

The embedded `classes.dex` is `PeGmsAttest.smali` assembled with google-smali
(`smali assemble --api 30`).
