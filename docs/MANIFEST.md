# Project manifests (Build 9, schemas 1 and 2)

After installing the current build and loading your authorized SDK, open Files > On My iPad > RecompKit > Projects. RecompKit creates Example on first launch without overwriting existing files. Copy your own project directory into Projects, with recompkit.json and all needed sources/headers. Tap Projects and choose the project. No document picker, Git credentials, shell scripts or JIT are required for compilation.

```json
{
  "schema": 1,
  "name": "RKExample",
  "bundle_id": "dev.recompkit.example",
  "version": "1.0",
  "build": "1",
  "sources": [
    "helper.c",
    "math.cpp",
    "main.m",
    "bridge.mm"
  ],
  "defines": {
    "RK_MULTIPLIER": "12"
  },
  "optimization": "1",
  "frameworks": [
    "UIKit",
    "Foundation"
  ]
}
```

Supported fields: schema (1 or 2); build 6 additionally supports an ordered static_libraries array of indexed ARM64 iOS archive paths. See BUILD6.md for new library and cache behavior. Remaining fields: name (ASCII product/executable name), bundle_id, optional version/build, sources (explicit list of .c/.cc/.cpp/.cxx/.m/.mm), optional include_dirs (relative directories), defines (object mapping identifier to string), optimization (0/1/2/3/s/z as a string), frameworks (SDK framework names). Unknown keys, raw compiler/link flags, commands, absolute paths, traversal, symlinked manifest/source/include directory paths and reserved builder bundle IDs are rejected. Only the builder's predefined compiler options and system libraries are used. iOS arm64, deployment target 16.0, C17, C++20, Objective-C ARC. Projects must be trusted source code; these checks are not a security sandbox for arbitrary compiler input, including #include directives. No custom resources, entitlements, frameworks bundled from disk, arbitrary linker options or on-device CMake/generators yet. Build 7 adds native archive creation and ordered source-library targets; see BUILD7.md.

## Product type and source-library targets (build 7)
The default product_type is app, so existing v1 manifests remain valid. Set product_type to static_library to export an unsigned, indexed ARM64 device archive rather than an IPA. It uses the same sources, defines, include directories and optimization; bundle_id is still required as a project identifier. Frameworks, prebuilt library inputs and nested library targets must be empty or omitted for a standalone archive. The consumer must provide its own link dependencies.

Schema 1 app manifests may add an ordered library_targets list of up to 32 entries, each exactly {"name":"UniqueName","sources":["path/to/source.c"]}. In schema 1 all targets share project-wide compile flags. Sources must be disjoint; at most 2048 total app translation units in build 9, with up to 512 members per archive (also the standalone archive limit). Build each target archive from its own sources and link objects, then generated archives in declaration order, then imported static_libraries and SDK frameworks. No cross-project graph, transitive dependency resolver, dynamic library creation are implemented. The archive writer handles indexed regular ARM64 iOS Mach-O objects with valid symbol tables and rejects unsupported formats, with a 512 MiB per-output cap. Object files are cached but archives are rebuilt on every run.

## Schema 2 target settings (Build 9)

Schema 2 permits `optimization`, `include_dirs` and `defines` in a library target. Optimization replaces the shared setting; include directories append after shared includes; target defines add or override shared values. A target cannot remove a shared include or define. Each translation unit uses its effective flags and cache identity. See TARGET_SETTINGS_FIXTURE.md for isolated cache invalidation tests.

## Compatibility audit before importing a large CMake project

Use a known-good, locally configured iOS compile database from an original or authorized application. Include the same explicit archive, framework, exclusion and target mapping options you would use for conversion:

```sh
python3 scripts/manifest-from-compdb.py /path/to/project /path/to/build \
  --name Sample --bundle-id dev.example.sample --audit \
  --library-target 'Engine=engine/*' --per-target-settings
```

The audit returns JSON and exits 0 if conversion is compatible or 2 if not. It reports the first blocker for each non-excluded command without executing any of them, and checks full-project compatibility (duplicates, target settings and limits, supplied link inputs) if all individual commands pass. It emits no manifest, does not loosen validation and does not infer a dependency graph, generated sources, link flags, resources or framework packaging. Correct the identified issues, rerun with the same options, then remove `--audit` to generate the manifest. Audit is capped at 8192 commands; normal build limits are unchanged.

## Persistent object cache
Preprocess each translation unit with the embedded Clang, hash its preprocessed output, and compile those exact bytes on a miss. Key includes installed compiler binary hash, SDK version/path, input path, language and flags. Header changes that affect preprocessed output invalidate the relevant objects without an additional dependency scanner. A shared macro/flag change conservatively changes the keys of all affected translation units; schema 2 effective target flags affect only the relevant translation units. Cache entries are committed by renaming a staging directory only after both object and checksum have been written; restored objects are checked against SHA-256. An interrupted build can be rerun and reuse committed objects, then link again. It does not resume a compiler invocation mid-file. A failed link requires restarting the app before a retry.

The cache lives in private Application Support, not the SDK or project folders. Each stored object is at most 64 MiB with a 512 MiB object-data cap; In build 5, new entries were skipped at capacity; build 6 evicts least-recently-used entries and exposes a cache management action. Deleting the app removes the cache, projects and SDK; back up or move user data out before reinstalling, and use the exact versioned artifact. Successful project builds retain the IPA or standalone archive, report, stage journal and log only; private transient build workspaces are removed after the build or on the next project run. Outputs use name-version-runUUID.ipa; the app bundle identifier remains the manifest's stable ID.

## Device acceptance for build 5
1. Install build 5; run the known compiler self-test, sign generated LocalTest and confirm 84.
2. Build project Example, expect 0 object cache hits / 4 misses and 4 writes if cache is empty and objects fit. Sign/install RKExample, expect 84.
3. Restart RecompKit and reload SDK; build Example again. Expect 4 hits / 0 misses. All translations still preprocess; linking and packaging rerun. Inputs (including any time-dependent macros) must remain unchanged.
4. In Files edit Projects/Example/factor.h: replace 7 with 8. Build again. Expected 3 hits / 1 miss and signed app displays 96. Restore 7 if desired.
5. Interrupt a cold build after at least one reported cache write, then reopen and rebuild the same unchanged project. Completed entries should be reused; do not assume mid-invocation resume.
6. Export reports/logs for each run. On 2026-12-19 the cold build, unchanged rebuild and header-edit tests succeeded for Example; the tester confirmed the final 96. Forced-interruption recovery remains pending. See VALIDATION.md for timings and scope.

## Resources (schema 2, integration branch)
`"resources": ["Assets", "config.json"]` (app, schema 2 only, ≤64 entries) copies project-relative files or directories into the `.app` root, preserving their relative paths (`Assets/x.png` → `Payload/App.app/Assets/x.png`). Enforced by `src/rk_resources.c`: no symlinks (including parent components), regular files only, printable ASCII names (no colon, control chars, backslash, `.`/`..`), ≤4096 files, ≤256 MiB, depth ≤16 below the first component, ≤8192 visited entries, case-insensitive file/directory collision rejection, `.DS_Store` skipped, and the reserved top-level names `Info.plist`, the executable, `_CodeSignature`, `embedded.mobileprovision`, `SC_Info`. Output is sorted, so IPAs stay deterministic. The report gets `resource_files` and `resource_bytes`. Resources do not enter object cache keys (they are not compiled). Use repeatable `--resource Assets --resource config.txt` in the converter to emit schema 2; the loader also checks nested contents before build. Resource names are limited to printable ASCII until Unicode filesystem collision handling is implemented. Do not edit project files concurrently with a build.

Not supported yet: compiling resources (storyboards, asset catalogs, `.metal`), embedded dynamic frameworks (need re-signing) and generating sources/headers during the build. Generated headers or sources must already exist in the project folder (e.g. exported from the original build tree) and be listed in `sources`/`include_dirs`; the compile-database converter accepts them if they live under the project root.

## External static libraries and complete-app checklist
Prebuilt third-party `.a` files go in `static_libraries` (indexed ARM64 iOS archives, validated); sources of dependencies are built with `library_targets` (schema 2 for per-target flags). Before the first representative build run `manifest-from-compdb.py --audit`, then build, then `scripts/verify-build.py`.

## Reusing prebuilt LLVM (macOS bootstrap)
The macOS bootstrap can reuse package-ready LLVM 22.1.8 static archives, the
pinned ioscc archive/header, resource headers and licenses. The SHA-256 identity
includes the upstream recipe pin, Xcode/Clang, SDK path/version/settings,
host architecture, CMake/Ninja and bootstrap/adapter/cache scripts.
The normal Apple preflight and application link/package still run on every build.

Local storage defaults to `.work/prebuilt/<identity>`; GitHub Actions uses an
exact-key build cache (no prefix fallback). No release asset is published.
The manifest verifies the complete file inventory and every file's size and
SHA-256 before use. This detects corruption, not malicious replacement: only
use trusted bootstrap-created caches. Missing or invalid caches fall back to
the full bootstrap; replaced local caches are preserved in a quarantine folder
for manual inspection/cleanup. GitHub cache eviction or branch scope can cause
misses. To intentionally bypass cached packaging inputs, set
`RK_FORCE_LLVM=1` (the upstream build can still resume its own work tree).
To inspect the identity without building, run `bash scripts/bootstrap-macos.sh --identity`.

This reduces cloud rebuilds but does not yet export compiler libraries for a
self-hosted RecompKit build on iPad. Codemagic can reuse local build storage if
retained, but remote cache reuse there is not configured.

## `embedded_frameworks` (schema 2, apps only)

Up to 16 project-relative `<Name>.framework` directories (flat iOS layout, no symlinks). Each is validated at load and again before linking: thin arm64 `MH_DYLIB`, platform iOS, `minos` 1–16.0, install name exactly `@rpath/<Name>.framework/<Name>`, `Info.plist` with `CFBundleExecutable=<Name>` and `CFBundlePackageType=FMWK`, and dependencies limited to `/usr/lib`, `/System/Library` or another embedded framework. The app links the binary directly with `-rpath @executable_path/Frameworks`; files are packaged under `Payload/<App>.app/Frameworks/`. `Frameworks` is a reserved top-level bundle name. Schema 1 rejects the key.

**Signing:** frameworks are packaged unmodified (external signature preserved if present). The IPA is unsigned/ad-hoc; the installer (e.g. sideloading tool) must re-sign the app and every embedded framework with the same identity. Not verified on a device.

## Build 10 status (host-tested only unless noted)

| Area | State |
|---|---|
| Resources, embedded frameworks (validator) | Implemented; validator host-tested (Linux); Foundation loader/link/package paths **not run** (need macOS preflight) |
| Prebuilt LLVM cache | Verified/staged with exact identity; old quarantines pruned; **not validated on macOS**. Cache keys are immutable: bump `rk-prebuilt-v1` to replace a bad entry; mind the 10 GB Actions cache limit |
| Converter | `@response` files (one level, in-root, ≤1 MiB, ≤4096 args) expanded; nested/outside/oversized rejected |
| Self-hosting | **Not yet possible**: needs `libioscc.a` + LLVM libs + headers (exported by the prebuilt cache), a schema 2 manifest listing `src/*.m|c`, and ld64.lld dylib/rpath behaviour verified on device |

## `file_sharing` (schema 2, apps only)
Boolean; when `true` the generated Info.plist adds `UIFileSharingEnabled` and `LSSupportsOpeningDocumentsInPlace` so the app's documents appear in Files (needed for a self-hosted RecompKit). Default off. See SELF_HOSTING.md for `prepare-selfhost.py`, `prepare-generated.py` and `--target-deps`. Device fixture `project-framework` (resources + two archive targets + embedded `RKFx.framework`) is created by `package-linux.sh`; its incremental steps are in the `prepare-examples.py` comment. Not run on a device.

### Static-library inventory (Build 10)
Schema 1 retains the limit of 128 imported static libraries. Schema 2 app manifests accept up to 256 ordered indexed ARM64 iOS archives (including libioscc); no archives are omitted by the self-host exporter. The converter automatically selects schema 2 for 129–256 archives. Run 50592060073 produced 162 archives; the former limit blocked only the self-host export.

## Build 11 candidate: structured compiler and link settings

Schema 2 optionally allows `forced_includes` (ordered list of up to 64 existing
project-relative regular files; no symlinks), and `fp_contract` (one of
`default`, `off`, `on`, `fast`). Library targets append their forced includes
after the shared list and may override fp_contract, including restoring the
compiler default. Forced includes are passed only to preprocessing so their
contents are compiled exactly once; floating-point contraction is passed to
both preprocessing and object compilation. Both settings enter the object
cache key. No flags are added for old manifests. Schema 1 rejects the new keys.

App manifests may supply `system_libraries` with unique names from
`z, m, iconv, compression, bz2, resolv, sqlite3`; the builder adds corresponding
`-l` arguments before its default system libraries. The SDK and linker must
provide these libraries. The converter understands separate `-include FILE`,
`-ffp-contract=off/on/fast` and repeated `--system-library NAME`; it emits schema 2
when necessary. Per-target forced includes must start with the app list.
Arbitrary compiler and linker flags remain rejected. See BUILD11.md for the
local upgrade and device fixture. Apple/device validation is pending.


### Additional Build 11 compatibility settings

Schema 2 supports ordered `system_include_dirs` (up to 128 project-relative
directories per scope; emitted as `-isystem`, not `-I`). Target directories
append after shared system directories. `language_standards` is an object
keyed by `c`, `c++`, `objective-c`, or `objective-c++`. C-family values:
`c89/c99/c11/c17/gnu89/gnu99/gnu11/gnu17`; C++-family values:
`c++11/c++14/c++17/c++20/gnu++11/gnu++14/gnu++17/gnu++20`.
Use `default` to restore the previous fixed builder standard (C17, C++20,
compiler default for Objective-C). A target can override individual language
keys. `visibility` accepts `default` (unchanged) or `hidden` (passes
`-fvisibility=hidden` in both compiler stages). All effective options enter
the cache key. ARC and the arm64 iOS deployment target remain fixed.

The converter now preserves supported `-std=` and `-isystem` values instead
of rejecting GNU standards or demoting system headers. Standards must be
consistent within each language in a group. Explicit `--archive-deps
libs/client.a=libs/base.a` sorts imported `--static-library` paths
in dependents-first order and rejects unknown paths, duplicate input names
and cycles. This is separate from `--target-deps` for source archives; it
does not discover libraries or dependencies from binaries. Without
`--archive-deps`, the original archive order (including repetitions) is
preserved. The device compiler/linker still needs validation with the new flags.
