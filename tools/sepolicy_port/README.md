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
