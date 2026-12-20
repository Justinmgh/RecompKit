# Build 11 local compatibility candidate

No new LLVM bootstrap is required for these source changes. The accepted Build 10
SelfHostProject already contains the compiler and all required archives. This
candidate has not been compiled with Apple Foundation or on iPad yet.

## Source-only local update

1. Preserve the running Build 10 app and back up SDK and projects outside its container.
2. Duplicate the confirmed **SelfHostProject** under a distinct folder in Projects.
   From this branch, replace only `src/rk_project.m` and `src/rk_project_build.h`
   in the duplicate. Leave the 162 archives, compiler headers and resource data intact.
3. In the duplicate's existing manifest change `version` to `0.9.0`, `build` to
   `11` and `bundle_id` to `dev.recompkit.selfhost11` so it installs separately.
   Do not add the new manifest keys to the self-host manifest: Build 10 reads it.
   The original lock describes the original export, not the modified copy; it
   must not be presented as a verified export. The on-device builder does not
   require this lock. Leave the original export unchanged.
4. Build using Build 10, sign and install the result separately. Launch it, load
   the same SDK, run the compiler self-test and Example (84).
5. Copy `examples/build11-compat` into the new app's Projects directory. Build,
   sign, and launch the IPA. Expected display: **59 / 38600999**. Rebuild unchanged
   (4 hits), then change only Core's `fp_contract` from fast to off (2 misses, 2 hits,
   same displayed result). Change only core.h (2 misses, 2 hits; result changes).
   The fixture checks forced include scope, GNU C11/C++17, system include paths,
   hidden symbols and zlib linkage. It does
   not prove floating-point contraction numerically; the cache identity checks
   that the compiler option is passed and scoped.
6. Send the reports and log if any step fails. Do not start a cloud bootstrap
   solely to test this patch.

## Optional verified update on a desktop (no Apple SDK required)

With a pristine exported SelfHostProject and this checkout, run:

```sh
python3 scripts/prepare-selfhost-update.py /path/to/SelfHostProject /path/to/SelfHost11 --version 0.9.0 --build 11 --bundle-id dev.recompkit.selfhost11
```

The script verifies the original lock, copies the existing LLVM libraries and
resource headers unchanged, installs current source files, updates the manifest,
and verifies a fresh lock before publishing a new directory. It refuses to modify
the original or an existing output. It does not rebuild or sign anything. Use the
manual two-file update above if working exclusively in the iPad Files app.

## Scope

- Schema 2 optional `forced_includes` (up to 64 per scope, ordered), `fp_contract`
  (default/off/on/fast), app-only `system_libraries` (fixed allowlist),
  `system_include_dirs`, `language_standards`, and `visibility`.
- Compile database converter and audit understand these fields; link libraries
  must be supplied explicitly; no raw arbitrary flags. Both source archive targets
  and imported archives can be sorted from explicitly declared dependency edges.
- Existing schema 1 and schema 2 manifests retain unchanged invocation flags.
- The standalone fixture is not bundled into the existing bootstrap.
- Next: generic large C++ cold/warm build and archive dependency inventory,
  multi-product framework creation, bundle resource mapping and additional
  explicitly validated compiler options. Parallel compilation remains deferred
  until compiler thread safety and memory behavior can be established.
