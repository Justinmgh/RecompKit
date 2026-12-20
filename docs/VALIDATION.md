# Validation history

## v0.2.0 — initial source-only checks
- Host C ZIP writer compiled with -std=c11 -Wall -Wextra -Werror. Four unit tests passed (roundtrip/CRC/executable mode, traversal rejection, duplicate rejection, missing source cleanup).
- Host C Mach-O inspector compiled with -std=c11 -Wall -Wextra -Werror. Three tests passed covering synthetic valid device, invalid CPUs/platform/type, truncated and malformed command/signature structures. Not cryptographic signature verification.
- Host C/C++ fixture test passed: cold result 42, incremental result 84, original C object unchanged.
- Both Bash scripts pass syntax checks. No actual LLVM cross-build or Objective-C compilation was performed because the environment lacks Apple SDK and Clang/CMake.
- Device suite, diagnostics, repeat linking, SDK access, signing, IPA boot and offline operation are unverified on hardware. Persistent cache, automatic resume, multi-threaded compiler and general CMake are not implemented.
- Copilot-specific review instructions included, but no Copilot review actually ran. GitHub repository was not accessible (404); source archive is the handoff.

## v0.2.1 pipeline increment
- Adapted the pinned upstream recipe to macOS and tested the adapter against the actual pinned upstream shell source plus three host unit tests.
- Manual Codemagic (M2 / Xcode 26.4) workflow and GitHub macOS workflow added. No automatic expensive workflow triggers.
- All source regression tests passed on Linux; scripts passed syntax checks. No runner execution, Apple SDK compile, IPA or device launch yet. Mac-specific linker and CMake configuration are provisional until validated in a real build.

## v0.2.1 build 4 — device acceptance, 2026-12-19
- GitHub Actions run #8 (50540348500) succeeded, including macOS SDK import regression checks and IPA packaging.
- Device report: iPadOS 27.4, SDK 18.2 loaded directly from local Documents, LLVM 22.1.8. All 14 suite steps passed in 1.540 s; expected compiler diagnostic was intentionally triggered and handled. Thermal state remained nominal.
- Four source files compiled (C, C++20, Objective-C, Objective-C++). Cold link took 0.068 s; second link took 0.057 s. Only math.cpp.o changed; three object SHA-256 hashes were unchanged. This demonstrates in-session object reuse, not a persistent cache.
- The exported LocalTest.ipa was independently inspected: ZIP CRC passed, SHA-256 matched the report, Mach-O was ARM64/iOS device executable (platform 2, deployment target 16.0, SDK 18.2), and the code-signature load command was in bounds. This is structural inspection, not cryptographic signing verification.
- The tester confirmed successful signing/installation and launch after being asked to verify the expected output "Compiled locally: 84". Device acceptance passed for this fixture. Actual airplane-mode and JIT-toggle state were not independently logged; operation without network or JIT must not be generalized solely from this report.
- Scope: no arbitrary project import, general CMake support, persistent dependency-aware cache, parallel compiler contexts or unattended background builds have been demonstrated yet. The sample's timing is not a performance extrapolation to larger projects.

## v0.3.0 build 5 — source changes, validation pending
- Linux host regression suite passed all 14 tests, including the new C/C++ preprocessed example (84 → 96 after header edit) and versioned artifact reference check. All three modified shell scripts pass bash -n.
- Added local-project manifest and persistent object cache tests (Foundation on macOS), plus Apple Clang device-SDK smoke tests for the preprocessed language modes. Configured to run before the expensive LLVM build. These checks and the embedded device project-builder path must pass before this milestone is considered validated.
- Device acceptance procedure: docs/MANIFEST.md. Keep the existing known-good self-test, then test cold/warm builds and a header edit across app restarts. No large-project performance claims yet.

## v0.3.0 build 5 — device results, 2026-12-19
- Cold manifest project RKExample compiled all four language modes in 1.048 s; all 12 stages passed. Cache 0 hits / 4 misses / 4 writes. SDK 18.2, LLVM 22.1.8, iPadOS 27.4. Independent structural inspection of the exported IPA: ZIP CRC, report SHA-256, ARM64 iOS executable, and bounded signature command passed.
- Original compiler self-test also passed all 14 stages on build 5 in 1.341 s.
- Unchanged project rebuild: 4 hits / 0 misses; ~0.603 s estimated from rounded stage logs (~42% less time than original cold run). A full app restart was requested; the log itself does not independently record the restart.
- After requested factor.h edit (7 to 8): helper.c missed; math.cpp, main.m, and bridge.mm hit. ~0.641 s estimated from rounded stage logs (~39% less time). Tester confirmed the resulting signed app reported the expected 96. Normal manifest build and header-sensitive object reuse are proven for this example.
- Not yet demonstrated: forced-interruption recovery, large projects, cache-capacity behavior on device, arbitrary libraries, parallel compilation, CMake, or operation with independently recorded airplane-mode/JIT-toggle state. Timing applies only to the sample.

## v0.4.0 build 6 — source validation
- 22/22 Linux regression tests passed: previous fixture, archive bounds and platform rejection, restricted compile database conversion, and host-native original library/36-source example outputs (108 and 384). Modified shell scripts passed syntax checks. The host examples use native host objects for the local test and are not evidence of device archive linking.
- Added macOS preflight using Apple Clang and ar to produce/check an indexed iOS device archive, plus Foundation manifest/eviction/clear regression tests. They run before LLVM. New device paths, UIKit project list, iOS process metrics, and actual imported library linking still require on-device acceptance. See BUILD6.md.

## v0.4.0 build 6 — device results, 2026-12-19/20
- Final source regression suite after addressing both Copilot review findings: 36/36 Linux tests passed, including 14 added converter tests. All review threads were addressed and the PR was merged as 440c8bd.
- Device self-test log: all 14 steps passed, including deliberately invalid C diagnostic and subsequent compilation/linking in all four languages. The tester confirmed the requested LibraryExample (108) and LargeExample (384) output values. The library-specific archive validation log and exported IPA were not supplied for independent inspection.
- Device report independently confirms RecompKit 0.4.0 build 6, iPadOS 27.4, SDK 18.2, LLVM 22.1.8: RKLargeExample warm build, 36 sources, 76/76 stages passed, 36 hits / 0 misses / 0 writes. Total wall time 0.734335 s (CPU time 0.690912 s); preprocessing 0.467264 s, link 0.063071 s. Summed stage time 0.601507 s excludes report/bookkeeping overhead. Structural Mach-O checks passed; generated IPA 74,798 bytes (reported; not independently inspected).
- Peak sampled physical footprint 86,606,856 bytes (82.59 MiB); peak sampled resident size 224,575,488 bytes (214.17 MiB). These are different process metrics, not continuous maxima or total system RAM. Thermal state remained nominal; object-cache accounting stayed at 49 entries / 144,896 object bytes, volume free bytes unchanged before/after. No large-scale speed estimate follows from this small example.
- Remaining device checks: capacity-driven LRU eviction and manual cache clearing, LargeExample header-edit invalidation, interruption recovery, and independently recorded offline/JIT state. On-device archive creation, general CMake, parallel compiler contexts and background execution are not implemented. Next planned milestone: create indexed static archives on-device and link original test projects against them.

## v0.5.0 build 7 — source validation
- Linux suite: 44/44 tests passed, including synthetic indexed archive symbol and member offset tests, deterministic output, malformed inputs and output preservation; host-native 260-source example linked with two host archives and returned 3072; source library and ordered targets returned 108; intentional failure fixture built after fixing the final source and returned 84. Host-only example tests use the host ar and cannot establish actual iOS linking.
- After Copilot review: 50/50 Linux tests passed, including validation of every symbol name, 64-bit indirect alias target bounds and termination, symbol-free objects without LC_SYMTAB, and empty symbol tables. Actual macOS and iPad build validation remains pending.
- New macOS preflight generates real ARM64 iOS objects, produces archives with the exact portable writer, compares deterministic outputs, and links both a multi-member archive and dependent archives using Apple's device linker. New Foundation loader tests check product types and source targets. Apple runner and iPad validation are pending.
- Device self-test gains an isolated 8-byte cache eviction/clear check. No real user cache data is altered by this test.

## Host parser fuzzing (Linux only, not device validation)
- `tests/test_parser_fuzz.py` builds `rk_macho.c` and `rk_archive.c` with ASan/UBSan and runs 4,000 deterministic mutations per parser (bit flips, byte overwrites, truncation, 32-bit field overwrites). One-off run of 200,000 mutations each: no sanitizer findings or crashes (13,259 Mach-O and 31,589 archive mutants still accepted, so valid-path code was exercised). `rk_zip.c` is a writer and is not covered. This is not coverage-guided fuzzing.
- Independent review: the original tests failed on a restricted Linux host because LeakSanitizer cannot inspect the process. The revised Linux-only harness explicitly disables leak detection while retaining fatal ASan/UBSan checks, avoids PIE for stable sanitizer shadow mappings, rejects invalid/empty/oversized seeds, validates the pristine seed, checks write errors and asserts both accepted/rejected mutants with a timeout. Mutation evaluation order and field endianness are explicit.
- Revised suite: 53/53 Linux tests passed. Repeated 200,000 mutations per parser with the revised driver: no sanitizer findings or crashes (13,617 Mach-O, 31,391 archive accepted). Leak detection, coverage-guided fuzzing, archive-writer fuzzing and Apple/device validation are not established by these tests.

## Host archive-writer robustness (Linux only, not device validation)
- `tests/test_archive_roundtrip.py` (8 tests; full suite 61/61): writer→independent Python decoder roundtrip of 12 random objects (symbol→member map, member bytes, 8-byte padding with odd trailing sizes); byte-identical output across different input paths, names and mtimes; every failure mode (missing/bad/directory/device input, missing output directory, dangling-symlink output) leaves no output; `RLIMIT_FSIZE` write-failure injection at six sizes leaves no partial file (verified the test fails when the `unlink` is removed); 512-member/512 MiB limits reject before output creation; 100,000-symbol and 1 MiB-name inputs succeed, 1,000,001 symbols and a 17 MiB name are rejected; wrapping/oversized `LC_SYMTAB` fields are rejected.
- `tests/archive_write_fuzz_driver.c`: ASan/UBSan mutation fuzzing of the writer (3,000 mutants per CI run). One-off 100,000-mutant run plus a LeakSanitizer run showed no findings. Each accepted mutant is checked for a structurally valid index, deterministic repeat output, and each rejected mutant for no output file.
- No defects found in `rk_archive_write.c`. Residual risks: inputs are read twice (scan then copy), so a file modified in between is only structurally re-checked; real Apple `ld`/LLD acceptance of the archives is still pending macOS/iPad validation; mutation fuzzing is not coverage-guided.

## compile_commands converter: CMake flag subset (Linux host only)
- `scripts/manifest-from-compdb.py` now also accepts `clang-NN`, flags deliberately omitted (`-g*` debug information, `-pipe`, `-fPIC` on the PIC-by-default iOS target, `-W*` warning policy including `-Werror`, `-w`, colour flags), `-mios-version-min=16.0`, and `-isystem` (mapped to a normal project include directory; a note is printed to stderr and system-header semantics are lost). New `--exclude GLOB` skips non-built sources (e.g. tests) before their flags are parsed; a build directory may be passed instead of the JSON file; databases over 64 MiB and non-object entries are rejected. `-std=gnu*`, nested or out-of-root/oversized (>1 MiB) response files, per-file divergent settings and all other flags remain rejected. Never executes commands; real CMake output for BO3 has not been tried. 68/68 host tests pass.
- Thread-safety of the embedded LLVM wrapper (`ioscc`, upstream, not in this repo, so its internals could not be audited): every in-repo call goes through `invoke()` on the single 16 MiB-stack build thread; the UI `busy` flag (main thread) prevents a second build thread. No in-repo lock protects `invoke()` itself, so safety rests on that invariant. Parallel compilation stays disabled. Before enabling it, review upstream for global/static state (LLVM `cl::opt`, `ManagedStatic`, cwd, `errs()` redirection, `exit()` paths) and add a mutex around `invoke()`. Not changed here to avoid conflicts with PR #10 (`src/main.m`).

## Build 9 integration repair (2026-12-20)
- Build 9's Storage UI called two undefined retention functions. Implemented the missing APIs in rk_project.m, with explicit manual deletion only, terminal report validation, a bounded report size, UUID scope, and protection for the latest three finished runs and the currently displayed diagnostics/output. Unknown, malformed, linked, oversized and interrupted runs are not eligible. No automatic deletion is enabled.
- Added retention selection/removal fixtures to the existing macOS Foundation driver (not run here). Linux: 80/80 Python/portable host tests passed; shell syntax and git diff --check passed. These checks do not compile UIKit or Foundation. macOS preflight, IPA generation and device Storage acceptance are still required.
- The assembled Build 9 branch already incorporated PR #13 and the ioscc audit. The wrapper's global state prohibits parallel compiler calls; no concurrency was enabled.

## Build 9 integrated device validation (2026-12-20)
- Integration commit 80f6dcd passed Apple preflight (workflow 50578996860) and bootstrap (workflow 50579137779); the integrated Linux suite passed 108/108.
- On iPadOS 27.4 with SDK 18.2 and LLVM 22.1.8, the StressExample warm report and journal independently agree: 1,024/1,024 object cache hits, zero misses/store failures, 2,056/2,056 passed stages, 4,112 complete journal records, four 255-member static archives, successful ARM64 link/validation/package. Wall time 4.105428 s, CPU 3.966076 s, sampled footprint 1,093,060,384 bytes, sampled RSS 629,309,440 bytes, nominal thermal state, reported IPA 131,848 bytes. This is a warm synthetic workload, not a cold-build or real-application performance estimate.
- Tester confirmed signed app screen outputs StressExample 12240 and TargetSettingsExample 624. A ScaleExample warm build log also showed 260 object hits and successful link/package. The target-specific cache counters, optimization/define invalidation, self-test report, interrupted/checkpoint reports, Storage retention action, original IPA hash and offline/JIT state were not independently verified in this session.
- Device report inspection exposed a Python verifier mismatch: the native cache match expression is serialized as integer 1, not JSON true. Host-only fix accepts exactly true or integer 1 for that field, rejects other values, and passes the original unmodified stress report/journal; 109/109 host tests passed. No new bootstrap necessary.
- Proceed with Gate B compatibility inventory and representative original/authorized application build preparation; retain the open Gate A acceptance items separately. No concurrency or unsafe preprocessing shortcuts enabled.

## Build 10 self-hosting preparation (host-only)
- Added `prepare-selfhost.py`, `prepare-generated.py`, converter `--target-deps`, schema 2 `file_sharing`, `project-framework` fixture, `tests/framework_check_driver.c` and `scripts/test-framework-macos.sh` (real ARM64 iOS dylib build, rk_framework validation, macOS-platform rejection, direct-dylib app link with `-rpath`, `otool` inspection; wired into `preflight-macos.sh`).
- Run: Linux host suite (see handoff for count). **Not run:** macOS preflight (including the new dylib step), Foundation loader/driver cases for `file_sharing` and frameworks, `package-linux.sh` framework build, any iPad execution.

## Build 10 review batch
- Fixed Actions run 50586483057: `test_resources` created case-only name pairs (`A`/`a`, `Dir`/`dir`, `Case/F`/`f`), impossible on macOS' case-insensitive APFS. Case-only collision tests now run only on case-sensitive volumes (probe in the test); unsafe-name, reserved-name and exact-duplicate coverage runs everywhere.
- Host suite: 161 tests pass on Linux. **Not run:** macOS rerun of the fix, Foundation driver, preflight, device. New: `verify-ipa.py`, `verify-selfhost.py`, cache recovery, diagnostics (ObjC, uncompiled here).

### Self-host integration follow-up
- Manual preflight now includes the Python host regression suite; both logs are uploaded.
- Filesystem-independent synthetic file/file, directory/directory and file/directory collision cases exercise the exact production comparator. Existing real-filesystem tests remain. Other Linux-only sanitizer flags are guarded.
- Bootstrap sample payload verification and selective fixture extraction from the IPA are covered by host tests. The export validates the actual archive and framework with C parsers on macOS.
- Link/package storage and memory diagnostics moved to their actual stages; Objective-C and device execution still require Apple validation.


## Build 10: completed self-hosting loop (2026-12-20)
- [Actions run 50593306230](https://github.com/Justinmgh/RecompKit/actions/runs/50593306230), commit `57421fa`: 166 macOS host cases discovered, 6 skipped, Apple preflight passed, verified prebuilt LLVM cache hit, bootstrap IPA and self-host export uploaded. Foundation accepted all 162 archives (8 app sources); archive and framework validation passed.
- Justin confirmed the signed compiler self-test, ResourceExample and FrameworkExample numeric results (84, 624, 876). The full signed resource status and diagnostic exports were not independently inspected.
- SelfHostProject appeared in the device project list (8 sources, 162 libraries). User-provided warm self-build log: 21/21 stages passed, 8/8 object cache hits, static-library validation 0.599 s, link 0.512 s, packaging 1.458 s; sum of logged durations 3.213 s. This is a warm build, not a cold compile benchmark.
- Justin confirmed installation of the locally generated RecompKit and building RKExample in that new copy. User-provided log: 12/12 stages passed, four cache misses (C, C++, Objective-C, Objective-C++), link 0.059 s, packaging 0.002 s, sum of logged durations 1.056 s. Justin confirmed the resulting signed installed app displayed 84.
- Acceptance: tested self-host cycle (local IPA creation -> external signing -> installed self-built compiler -> local build -> signed example launch) passed. Keep the known-good bootstrap and authorized SDK backed up. Cold self-build timings, report/journal hashes, memory peaks, airplane mode and broader project compatibility are not independently verified. No new cloud build or merge was needed to record this milestone.
