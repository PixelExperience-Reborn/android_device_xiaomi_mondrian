# What a reboot keeps

`pe_boot_diag.sh` checks, on the phone as root, three reports on the build with
the policies (enforcing):

- after a reboot the dark theme is off again and Wi-Fi is on again, although
  the dark theme was on and Wi-Fi off before it;
- the notification shade does not look right with the dark theme;
- after a boot the battery icon is gray and empty, without the percentage,
  until a charger is connected.

Run the same command twice:

```
su -c "sh /sdcard/Download/pe_boot_diag.sh"
```

1. Turn the dark theme on and Wi-Fi off, wait a minute, run it: it notes the
   state.
2. Reboot, do not connect a charger, unlock, look at the battery icon, run it
   again.

Every run writes a new report,
`/sdcard/Download/pe_boot_diag/pe_boot_diag_<date>_<time>.txt`; from the second
run on, it compares the state with the note of the boot before.

The dark theme and the Wi-Fi state are both settings of SettingsProvider. To
tell why a reboot loses them, every run also renews two probes: the setting
`global/pe_boot_diag_probe` and the file `/data/local/tmp/pe_boot_diag_probe`.
After the reboot:

- both probes lost: the boot did not keep its writes to /data (userdata
  checkpoint not committed; see the checkpoint and slot section);
- only the setting lost: SettingsProvider did not write its file (see the
  SettingsState lines and the SELinux denials);
- both kept, yet the dark theme or Wi-Fi changed: something changed them during
  the boot (see the UiModeManager and Wi-Fi lines of the boot log).

The note is kept in `/metadata/pe_bootlog`, which a reboot never rolls back.
`--clean` removes the note and both probes.

The report also holds the battery state now (BatteryService, every power
supply with its SELinux label and values, the health HAL and batterysecret logs,
what SystemUI received), the dark theme and color state (UiModeManager,
ThemeOverlayController, theme overlays), the previous shutdown (pstore) and the
SELinux denials of the parts involved.

Personal data stays out of the report: quoted text in logs (network names) is
masked, Wi-Fi driver and supplicant lines are left out, and so are app package
names, MAC addresses, e-mail addresses, phone numbers, long numbers, long hex
strings and the sunrise and sunset times of the dark theme schedule. The rules
of "Rules" are counted, never printed.
