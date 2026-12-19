# Project manifests (v0.3.0 Example validated)

After installing build 5 and loading your authorized SDK, open Files > On My iPad > RecompKit > Projects. RecompKit creates Example on first launch without overwriting existing files. Copy your own project directory into Projects, with recompkit.json and all needed sources/headers. Tap Build project… and enter the directory name (Example by default). No document picker, Git credentials, shell scripts or JIT are required for compilation.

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

Supported fields: schema (1); build 6 additionally supports an ordered static_libraries array of indexed ARM64 iOS archive paths. See BUILD6.md for new library and cache behavior. Remaining fields: schema (1), name (ASCII product/executable name), bundle_id, optional version/build, sources (explicit list of .c/.cc/.cpp/.cxx/.m/.mm), optional include_dirs (relative directories), defines (object mapping identifier to string), optimization (0/1/2/3/s/z as a string), frameworks (SDK framework names). Unknown keys, raw compiler/link flags, commands, absolute paths, traversal, symlinked manifest/source/include directory paths and reserved builder bundle IDs are rejected. Only the builder's predefined compiler options and system libraries are used. iOS arm64, deployment target 16.0, C17, C++20, Objective-C ARC. Projects must be trusted source code; these checks are not a security sandbox for arbitrary compiler input, including #include directives. No custom resources, entitlements, frameworks bundled from disk, arbitrary linker options or on-device CMake/generators yet. Static library creation is not supported on device.

## Persistent object cache
Preprocess each translation unit with the embedded Clang, hash its preprocessed output, and compile those exact bytes on a miss. Key includes installed compiler binary hash, SDK version/path, input path, language and flags. Header changes that affect preprocessed output invalidate the relevant objects without an additional dependency scanner. A macro/flag change conservatively changes the keys of all translation units. Cache entries are committed by renaming a staging directory only after both object and checksum have been written; restored objects are checked against SHA-256. An interrupted build can be rerun and reuse committed objects, then link again. It does not resume a compiler invocation mid-file. A failed link requires restarting the app before a retry.

The cache lives in private Application Support, not the SDK or project folders. Each stored object is at most 64 MiB with a 512 MiB object-data cap; In build 5, new entries were skipped at capacity; build 6 evicts least-recently-used entries and exposes a cache management action. Deleting the app removes the cache, projects and SDK; back up or move user data out before reinstalling, and use the exact versioned artifact. Successful builds retain the IPA, report and log only; private transient build workspaces are removed after the build or on the next project run. Outputs use name-version-runUUID.ipa; the app bundle identifier remains the manifest's stable ID.

## Device acceptance for build 5
1. Install build 5; run the known compiler self-test, sign generated LocalTest and confirm 84.
2. Build project Example, expect 0 object cache hits / 4 misses and 4 writes if cache is empty and objects fit. Sign/install RKExample, expect 84.
3. Restart RecompKit and reload SDK; build Example again. Expect 4 hits / 0 misses. All translations still preprocess; linking and packaging rerun. Inputs (including any time-dependent macros) must remain unchanged.
4. In Files edit Projects/Example/factor.h: replace 7 with 8. Build again. Expected 3 hits / 1 miss and signed app displays 96. Restore 7 if desired.
5. Interrupt a cold build after at least one reported cache write, then reopen and rebuild the same unchanged project. Completed entries should be reused; do not assume mid-invocation resume.
6. Export reports/logs for each run. On 2026-12-19 the cold build, unchanged rebuild and header-edit tests succeeded for Example; the tester confirmed the final 96. Forced-interruption recovery remains pending. See VALIDATION.md for timings and scope.
