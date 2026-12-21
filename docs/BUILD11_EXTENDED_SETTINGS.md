# Build 11 candidate – bounded native compiler and linker settings

This batch changes the on-device manifest loader and native build pipeline,
as well as the host converter, combined preflight and portable exporter.
It requires a new Build 11 compiler binary; the current Build 10 app
intentionally rejects the new manifest keys. No IPA was built for this
candidate yet. Old manifests omit the optional keys and keep the original
argument construction and normalized report fields.

## Manifest schema 2 additions

| Field | Scope | Semantics |
| --- | --- | --- |
| forced_includes | app/standalone archive and library target | Ordered project-relative regular files, up to 32 effective entries; library targets append to the shared list. |
| compiler_options | app/standalone archive and library target | Allowlisted options only: -fwrapv, -fno-strict-aliasing, -fno-omit-frame-pointer. A target's explicit list replaces the shared list (including an empty list). |
| system_libraries | app only | Ordered SDK names from z, bz2, sqlite3, iconv, xml2, resolv; duplicate names rejected. |
| weak_frameworks | app only | SDK framework names; appended with -weak_framework, combined strong/weak count at most 32, no overlap or case-insensitive duplicates in weak entries. |

The new settings are opt-in. The loader still rejects raw flags, shell
commands, compiler plugins, response-file injection and unsafe forced
include paths. Options change numerical or optimization behavior only
when explicitly selected. Fast-math, arbitrary CPU/ABI options, exceptions,
RTTI overrides and deployment-target changes remain unsupported.

The native compiler resolves forced include paths at load and again before
preprocessing, appends them after include directories and defines, and
does not apply them a second time during compilation of the already
preprocessed stream. Compiler options are passed to both driver invocations
and are included in the existing content-addressed object cache key.
Link-only options are not part of object keys; archives and link run again
after an edit. A new compiler binary naturally has a different cache
identity. A matching cache key still requires matching preprocessed bytes.
No timestamp-only cache skipping or parallel compilation is enabled.

The linker adds explicit weak SDK frameworks and allowed SDK library
names after user archives/framework inputs, then links the existing
System, objc and c++ libraries. Availability of a library/stub in the
selected SDK is not guaranteed by the name allowlist; the real link
must succeed. Weak-link users must still guard use of unavailable APIs.
The builder does not infer a dependency's required system libraries.

## Host configuration and export

The compile-database converter now recognizes a separate
`-include <path>` option when the file resolves directly relative to the
command directory (or an absolute path within the project), and the three
allowlisted compiler options. It does not infer include-search resolution,
accept attached -include forms, or guess conflicting/per-file settings.
Target forced includes must start with the app's list; target compiler
options replace the app list. New options automatically emit schema 2.

    python3 scripts/manifest-from-compdb.py PROJECT BUILD \
      --name MyApp --bundle-id dev.example.app \
      --system-library z --weak-framework Metal --audit

The existing combined preflight accepts the same explicit link options.
Link inventory is still a review step: a successful compile audit is not
proof that a Build 11 binary can link or run a given project. The portable
exporter includes directly declared forced headers even when they are
outside explicit include directories.

## Candidate device fixture

    python3 scripts/prepare-extended-fixture.py /path/to/RKExtended

The project uses three sources, one native archive, forced shared and
target-specific headers (intentionally without include guards), explicit
target compiler-option replacement, a defined signed-overflow behavior,
zlib CRC32, weak Metal linkage and one resource. It cannot run on Build 10
because that manifest loader does not support these keys. Wait for the
new compiler binary before testing.

1. With the new compiler and a fresh project cache, build RKExtended.
   Expect 3 misses and one archive, successfully packaged IPA.
2. Sign/install externally and launch. Expected Result: 42, Resources: OK,
   Metal: available on the target iPad. Negative results -1/-2 indicate
   the wrap or zlib assertion failed. Metal is present on the test device;
   this test does not demonstrate behavior on systems lacking Metal.
3. Rerun unchanged; expect 3 hits if retained.
4. Edit config/core.h: RK_CORE 2 to 3; expect 1 miss (Core), 2 hits (app),
   signed result 43. Restore afterward; resource status remains OK.
5. On a copied project, change only app-level compiler_options (e.g. append
   or remove -fno-omit-frame-pointer without removing -fwrapv). The Core
   target explicitly replaces the option list, so expect two app misses
   and one Core hit if cache is retained. Result stays 42.
6. On a copied manifest, set an unrecognized compiler option, missing forced
   header, unlisted SDK library name, or duplicate strong/weak framework.
   Each must be rejected before compilation.
7. For weak-link evidence, inspect the produced executable's relevant
   Mach-O load command (LC_LOAD_WEAK_DYLIB for Metal); the runtime output
   alone does not distinguish strong from weak linking.

Rollback: keep the previously working Build 10 IPA and SDK/project backup.
Use an isolated bundle ID where possible. Do not overwrite or replace the
known-good installation merely to test a candidate.

## Evidence and gate

- Actual local GCC host tests exercise forced-header preprocessing once,
  compiling the exact preprocessed C++ stream, option semantics and the
  fixture C++/zlib core. Outputs 42 and 43 pass after editing the Core header.
  The host entry point is not the Objective-C++ UIKit/Metal UI.
- Python converter, preflight and export tests cover new fields and reject
  malformed/unsupported values; legacy regression cases remain passing.
- Foundation loader tests and a real Apple SDK compile/link smoke test
  were added for later local macOS preflight. Shell syntax is checked here,
  but macOS/Foundation/Apple Clang and the embedded iOS compiler are not
  present in this Linux environment; those new native tests were not run.
- No new cloud build or Copilot session. No new IPA or release exists yet.
- Archive caching is intentionally deferred: the observed 99-source
  fixture spent only 4.4 ms (0.4% of wall time) in archive creation, and
  incorrect cache reuse would risk link correctness. Measure larger
  archives first; preserving source/cache correctness is more important.
