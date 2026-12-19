# Validation — v0.2.0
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
