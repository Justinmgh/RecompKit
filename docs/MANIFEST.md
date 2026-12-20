# Project manifests (v0.5.0 prototype)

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

Supported fields: schema (1); build 6 additionally supports an ordered static_libraries array of indexed ARM64 iOS archive paths. See BUILD6.md for new library and cache behavior. Remaining fields: schema (1), name (ASCII product/executable name), bundle_id, optional version/build, sources (explicit list of .c/.cc/.cpp/.cxx/.m/.mm), optional include_dirs (relative directories), defines (object mapping identifier to string), optimization (0/1/2/3/s/z as a string), frameworks (SDK framework names). Unknown keys, raw compiler/link flags, commands, absolute paths, traversal, symlinked manifest/source/include directory paths and reserved builder bundle IDs are rejected. Only the builder's predefined compiler options and system libraries are used. iOS arm64, deployment target 16.0, C17, C++20, Objective-C ARC. Projects must be trusted source code; these checks are not a security sandbox for arbitrary compiler input, including #include directives. No custom resources, entitlements, frameworks bundled from disk, arbitrary linker options or on-device CMake/generators yet. Build 7 adds native archive creation and ordered source-library targets; see BUILD7.md.

## Product type and source-library targets (build 7)
The default product_type is app, so existing v1 manifests remain valid. Set product_type to static_library to export an unsigned, indexed ARM64 device archive rather than an IPA. It uses the same sources, defines, include directories and optimization; bundle_id is still required as a project identifier. Frameworks, prebuilt library inputs and nested library targets must be empty or omitted for a standalone archive. The consumer must provide its own link dependencies.

App manifests may add an ordered library_targets list of up to 32 entries, each exactly {"name":"UniqueName","sources":["path/to/source.c"]}. All targets share the project-wide compile flags. Sources must be disjoint; at most 2048 total app translation units in build 9, with up to 512 members per archive (also the standalone archive limit). Build each target archive from its own sources and link objects, then generated archives in declaration order, then imported static_libraries and SDK frameworks. No cross-project graph, transitive dependency resolver, dynamic library creation or per-target compiler flags are implemented. The archive writer handles indexed regular ARM64 iOS Mach-O objects with valid symbol tables and rejects unsupported formats, with a 512 MiB per-output cap. Object files are cached but archives are rebuilt on every run.

## Persistent object cache
Preprocess each translation unit with the embedded Clang, hash its preprocessed output, and compile those exact bytes on a miss. Key includes installed compiler binary hash, SDK version/path, input path, language and flags. Header changes that affect preprocessed output invalidate the relevant objects without an additional dependency scanner. A macro/flag change conservatively changes the keys of all translation units. Cache entries are committed by renaming a staging directory only after both object and checksum have been written; restored objects are checked against SHA-256. An interrupted build can be rerun and reuse committed objects, then link again. It does not resume a compiler invocation mid-file. A failed link requires restarting the app before a retry.

The cache lives in private Application Support, not the SDK or project folders. Each stored object is at most 64 MiB with a 512 MiB object-data cap; In build 5, new entries were skipped at capacity; build 6 evicts least-recently-used entries and exposes a cache management action. Deleting the app removes the cache, projects and SDK; back up or move user data out before reinstalling, and use the exact versioned artifact. Successful project builds retain the IPA or standalone archive, report, stage journal and log only; private transient build workspaces are removed after the build or on the next project run. Outputs use name-version-runUUID.ipa; the app bundle identifier remains the manifest's stable ID.

## Device acceptance for build 5
1. Install build 5; run the known compiler self-test, sign generated LocalTest and confirm 84.
2. Build project Example, expect 0 object cache hits / 4 misses and 4 writes if cache is empty and objects fit. Sign/install RKExample, expect 84.
3. Restart RecompKit and reload SDK; build Example again. Expect 4 hits / 0 misses. All translations still preprocess; linking and packaging rerun. Inputs (including any time-dependent macros) must remain unchanged.
4. In Files edit Projects/Example/factor.h: replace 7 with 8. Build again. Expected 3 hits / 1 miss and signed app displays 96. Restore 7 if desired.
5. Interrupt a cold build after at least one reported cache write, then reopen and rebuild the same unchanged project. Completed entries should be reused; do not assume mid-invocation resume.
6. Export reports/logs for each run. On 2026-12-19 the cold build, unchanged rebuild and header-edit tests succeeded for Example; the tester confirmed the final 96. Forced-interruption recovery remains pending. See VALIDATION.md for timings and scope.
