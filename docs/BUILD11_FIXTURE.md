# Build 11: multi-target application fixture

Generate an original, standalone project using only Python (no SDK, download
or cloud runner needed):

    python3 scripts/prepare-cmake-fixture.py /path/to/RKMultiTarget

The destination must not exist and its parent must exist. If an I/O failure
interrupts preparation, inspect the incomplete directory and choose a new
destination. The generator does not overwrite existing projects.

## Contents and acceptance expectations

- 99 iOS translation units: 2 app, 33 Engine, 32 Math, 32 Data.
- Three native static archives, linked in dependent-first order
  Engine, Math, Data; Engine calls both dependencies.
- Math uses optimization 2 and a generated factor header; Data uses a
  target-specific macro RK_DATA_BIAS=3. App and Engine use optimization 1.
- The portable schema 2 manifest includes the generated header directory and
  an Assets/message.txt resource. The separate host entry point is not part
  of the iOS manifest. The app UI uses UIKit and displays the computed result
  and resource status. Nothing proprietary is included.
- Configuration template and generated-spec.json reproduce the header with
  the existing prepare-generated.py tool. CMake independently configures
  the same template into its build directory.

## Host configuration (optional, local machine only)

The portable project already includes a RecompKit manifest, so CMake is not
required for the first device fixture build. For an actual CMake File API
audit, use a local Mac with Xcode/iPhoneOS SDK, CMake and Ninja. From the
generated directory:

    mkdir -p build-ios/.cmake/api/v1/query
    touch build-ios/.cmake/api/v1/query/codemodel-v2
    cmake -S . -B build-ios -G Ninja -DCMAKE_SYSTEM_NAME=iOS \
      -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_SYSROOT=iphoneos \
      -DCMAKE_OSX_DEPLOYMENT_TARGET=16.0 -DCMAKE_BUILD_TYPE=

This is a proposed configuration command, not one already executed.
Use the File API index/codemodel for that configuration to identify the
four target JSON files. Run the combined preflight with the actual
compile database and the selected app/three static target JSON files:

    python3 /path/to/RecompKit/scripts/preflight-cmake-project.py . build-ios \
      /path/to/target-RKMultiTarget.json --name RKMultiTarget \
      --bundle-id dev.recompkit.multitarget \
      --library-target 'Engine=engine/*' --library-target 'Math=math/*' \
      --library-target 'Data=data/*' --target-deps Engine=Math,Data \
      --per-target-settings --resource Assets \
      --library-target-json Engine=/path/to/target-Engine.json \
      --library-target-json Math=/path/to/target-Math.json \
      --library-target-json Data=/path/to/target-Data.json

The actual target filenames include CMake-generated suffixes; do not use
the placeholders literally. Resolve all audit blockers rather than dropping
flags. The CMake-generated header is under build-ios/generated; the portable
manifest instead uses generated/factor.h. If a separate converter-generated
manifest is created, include its generated input directory in the export.
No automatic compatibility or CMake configuration is claimed for arbitrary
projects.

## iPadOS device acceptance (using existing Build 10)

Use a fresh exported fixture folder (do not overwrite existing Projects).
Copy it to RecompKit Projects, load the authorized iPhoneOS SDK. Keep the
original and self-built compiler installations as rollback references.

1. Cold build: expect 99 misses if the fixture is new and cache has room,
   three archives, a packaged IPA. Sign and launch externally; expect
   **Result: 1904** and **Resources: OK**.
2. Unchanged warm build: expect 99 hits and no misses if all objects remain
   cached; same result and resource status after signing/launch.
3. Edit generated/factor.h: replace RK_FACTOR 7 with 8. Expected 32 Math
   misses and 67 hits; sign and launch, expect **1936**.
4. Restore the header. If original cache entries were retained, expect
   all hits; otherwise misses are acceptable for evicted entries. Result
   returns to 1904. Do not mix this with the resource test.
5. Change Assets/message.txt to a different string; expect no object misses
   when cache is intact, result 1904 and **Resources: FAILED**. Restore
   resource text to exactly resource-ok followed by a newline.
6. Retain reports, stage journals and log; record wall time, physical
   footprint, IPA size, storage, thermal state and actual signed launch.
   Unexpected misses or a failed launch must be investigated before merging.

## Evidence boundaries

The native host regression actually compiles the C++ core with GCC and
creates/links three archives using ar and g++; it asserts outputs 1904 and
1936 on a header-only edit, independently checks that exactly 32 of 99 host
preprocessed translation units changed, and recompiles just those 32.
Host main.cpp substitutes for the iOS Objective-C++ UI translation unit.
The converter/preflight regression uses synthetic File API and compile
database records representing the fixture and checks the manifest roundtrip.
The generator is tested for deterministic output and for refusing an existing
project. The old prepare-generated.py tool reproduces the header.

Not yet verified: actual CMake-generated iOS records, Objective-C++/UIKit
compilation, ARM64 Mach-O archives and linkage, actual iPad cache hits,
IPA packaging, signing and launch. The project fixture is preparatory work;
it does not require or initiate a new RecompKit bootstrap.
