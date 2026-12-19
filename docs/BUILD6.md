# RecompKit v0.4.0 (build 6) acceptance

This iteration adds linked static archives, a native project list, sampled profiling, a bounded LRU object cache and a host-side CMake compile database converter. All remain subject to device testing.

## Test sequence
1. Back up SDK and your Projects folder before uninstalling any older signed builder. Install RecompKit-0.4.0-build6-bootstrap.ipa. Load SDK. Open Projects. The original Example and new LibraryExample/LargeExample should appear; existing projects are never overwritten.
2. Run compiler self-test, expecting the old successful 84 result. Then select LibraryExample and build. The report should show validation of libs/libfactor.a with one ARM64 iOS object, 4 source cache misses on a cold cache, a valid executable and unique IPA. Sign and launch the IPA; expected **Compiled locally: 108**.
3. Build LargeExample (36 translation units: 32 small part files and the four fixture sources). Expected cold 36 misses; result **Compiled locally: 384**. Rebuild unchanged after restarting and reloading SDK; expect up to 36 hits if cache is retained. Edit parts/part.h from 1 to 2; 32 dependent source files should miss, four unrelated files hit; expected **Compiled locally: 768**. This is a modest scale test, not a game-size workload benchmark.
4. Tap Cache in the navigation bar. Check entries and object bytes. Only if desired, clear compiled objects and verify projects/SDK remain, then rebuild one example. Automatic LRU eviction and corruption repair are also exercised by small-budget macOS host regression tests. Forced interruption recovery remains a separate device test.
5. Export report.json and build.log. Report has per-stage process CPU time and post-stage resident/physical footprint samples, sampled peaks (not continuous maximum RAM), process start/end, volume free bytes before/after, IPA size and object cache statistics. Measurements are process-wide; iPadOS background activity can affect volume free bytes. No concurrent compiler calls.

## Static library support

Manifest v1 gains optional `static_libraries`, an explicitly ordered array of paths relative to the project root, e.g.:

```json
"static_libraries": ["libs/libfactor.a", "libs/libutility.a"]
```

Only regular, indexed ar archives of ARM64 iOS-device Mach-O object members are accepted (no thin archives, universal/fat archives, simulator/macOS objects, LLVM bitcode, or object members with no iOS platform marker). The validator bounds-checks archive and Mach-O headers and expects an index; LLD still validates symbol tables, relocations and link compatibility. Library paths and archive SHA-256 are in the report. Link against your own or authorized prebuilt libraries in manifest order; no arbitrary linker flags. Archive creation on the iPad is not implemented. The bundled library is our original tiny test code, archived during the host bootstrap. Libraries are read in place; do not edit the project during a build.

## Cache
Object entries are private, touch-on-verified-hit least-recently-used. At 512 MiB of object content, older entries are discarded as needed before staging a new one. Each object is limited to 64 MiB. Metadata/directory overhead is not included in the limit. The current build workspace owns its own copies of objects, so eviction cannot invalidate objects already selected for the link. Clearing removes only cache entries, not SDK, manifests, sources or output IPAs.

## CMake preparation
On a capable host, configure CMake to emit compile_commands.json (CMAKE_EXPORT_COMPILE_COMMANDS=ON). For the restricted manifest v1 flag subset, convert without executing any compile command:
```bash
python3 scripts/manifest-from-compdb.py /path/to/project /path/to/build/compile_commands.json \
  --name MyApp --bundle-id dev.example.myapp --framework UIKit --framework Foundation \
  --static-library libs/libmine.a > /path/to/project/recompkit.json
```

Use a new output file or back up an existing manifest before redirection. The converter requires explicit C17/C++20 modes, ARC for Objective-C/Objective-C++, single-source commands, identical include directories, defines and optimization across translation units, project-local input/include paths, and no plugins/shell commands/raw unsupported flags. It refuses incompatible target/SDK flags, symlinked project paths, per-file settings and manifests exceeding the device loader’s path, field, collection or 1 MiB JSON limits rather than approximating. Link libraries and frameworks must be supplied manually; the database does not record link commands. This is not a general CMake importer or an on-device CMake runtime.
