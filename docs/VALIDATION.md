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
