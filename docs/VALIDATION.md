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
