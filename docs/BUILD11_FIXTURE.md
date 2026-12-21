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

## Device acceptance update (2026-12-21)

The tester reported a successful iPad build and launch with the existing RecompKit Build 10. The supplied screenshot shows `Result: 1904` and `Resources: OK`. The separately supplied IPA passed ZIP CRC checks, contains the expected app executable, Info.plist and exact `resource-ok\n` asset, and its executable is a thin ARM64 Mach-O executable (iOS platform 2, minimum iOS 16.0). Bundle ID: `dev.recompkit.multitarget`; IPA size: 77,972 bytes; SHA-256: `cd0267373975f932e4452198779aa62e88c6a3cc1c6c3f207cce3d4357addda8`. The Mach-O contains a code-signature load command; signature validity was not independently verified. Screenshot confirms the reported installed app launch; no independent byte-for-byte match to the signed installed app is claimed. No device build report or journal was supplied, so cache hit/miss counts, wall time, memory, cold/warm status and individual archive stages remain unverified. Next: unchanged rebuild, then header-change acceptance (expected output 1936; expected 32 misses/67 hits if cache is retained). No new cloud run is required.

### Incremental-device report (2026-12-21, 21:26 CET)

RecompKit 0.8.0 Build 10, embedded Clang 22.1.8, local SDK 18.2, iPadOS 27.4. The tester supplied report.json, stages.ndjson and build.log for run `43AD1ABD-54C0-49EE-BA34-61137297179B`. All 205 stages passed with exit 0; 410 journal events form matching start/finish pairs and every finish step matches the report. The log shows 2/2 app hits, 33/33 Engine hits, 32/32 Data hits and 32/32 Math misses. All 32 misses were written with zero store failures or evictions (67/99 hits, 32/99 misses). Three static archives and the iOS ARM64 executable were validated/generated; resource count 1 (12 bytes), report IPA size 77,972 bytes, report SHA-256 `50b639ff133b225a9412c9bba6c674c353274e3865037c7271f0c6ecbae94b1d`. The newer IPA itself was not supplied, and the edited source bytes were not independently inspected. This confirms the expected incremental compilation pattern, not the signed launch of the changed IPA.

Total 1.1494167 s; preprocess 0.4604457 s, object phase 0.1725935 s, archive 0.0044318 s, link 0.0695941 s, package 0.0021872 s, other stages 0.0295076 s, outside stages 0.4106567 s. Sampled peak physical footprint 100,811,712 bytes (~96.14 MiB), sampled peak resident 184,451,072 bytes (~175.91 MiB); nominal thermal state throughout. Cache grew by 32 entries/16,640 bytes. Cold and unchanged warm timing are still not supplied; no speedup vs a cold run can be quantified. Next: confirm signed output 1936 with Resources OK and retain warm report if available. The measurements are specific to this fixture, not large-project performance predictions.

### Incremental launch acceptance (2026-12-21)

The tester subsequently supplied an iPad screenshot at 21:26 CET displaying `Result: 1936` and `Resources: OK`. Together with the matching incremental report/log/journal, the expected header-change build and app launch are accepted for this fixture. The app start is confirmed by the tester's screenshot; the newer IPA bytes and signature were not independently inspected. Cold/warm timing, unchanged warm-cache counts, resource-only mutation and general CMake configuration remain separate outstanding checks. This is validation of the fixture on Build 10, not a new Build 11 compiler release or a general compatibility claim.
