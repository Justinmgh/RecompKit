# RecompKit — v0.7.0 project builder prototype
Native ARM64 C/C++/Objective-C compilation on iPadOS without Henge, a VM, jailbreak, or JIT for compilation. The first end-to-end device build was verified on an iPad on 2026-12-19 (build 4): all 14 build-suite steps passed, the exported IPA was structurally checked, and the tester confirmed successful installation and launch with the expected result. The sample took 1.54 seconds; this is not a benchmark for a large project.

## Project builder (v0.8.0 — Build 10 candidate; Build 9 device validation)

Build 10 adds raw app resources to schema 2 manifests. ResourceExample validates nested and root files using two native static library targets. See [Build 10 acceptance](docs/BUILD10.md).
Copy your own source folder into RecompKit > Projects, add a declarative recompkit.json, load the SDK and open Projects. The bundled Example, LibraryExample and LargeExample are created without overwriting user files. v0.4.0 accepts ordered indexed ARM64 iOS static archives, shows process CPU/memory/disk samples, and adds a bounded LRU object cache with a clear action. See [Build 6 acceptance and static library guide](docs/BUILD6.md). Compilation is serial; completed objects are cached across launches using preprocessed content and compiler/settings identity. Rerun interrupted builds to reuse completed objects. See [manifest guide and device acceptance](docs/MANIFEST.md). A restricted host-side compile database converter prepares manifests; no arbitrary shell execution or general CMake execution yet. Build 7 adds deterministic indexed static archive creation, ordered source-library targets, an isolated device cache-policy test, and larger/recovery fixtures. See [Build 7 acceptance](docs/BUILD7.md).

Device test on 2026-12-19: cold build 1.048 s (0 hits, 4 misses, 4 writes); warm build ~0.603 s (4 hits); header edit ~0.641 s (3 hits, 1 miss), and the tester confirmed the resulting app displayed the expected 96. Durations for warm/edit runs are sums of rounded log stages. These are sample results, not large-project benchmarks. Build 7 confirmed reuse after repairing a source error; forced termination remains untested.

Build 6 test session (2026-12-19/20): the tester confirmed expected LibraryExample and LargeExample outputs (108 and 384). LargeExample warm report: 36 sources, 36 cache hits, 76/76 stages passed, **0.734 s** total, 82.59 MiB peak sampled physical footprint and 214.17 MiB peak sampled RSS. Measurements apply only to this small example; archive-specific log, device cache eviction/clear and large-example header-edit tests remain outstanding.

Build 7 logs confirm 260/260 cache hits and 2.676 s total for ScaleExample; ResumeExample after source repair reused 12 objects and compiled 1 in 0.779 s. Build 8 adds a per-build cache index, cooperative stopping, a deterministic 12-object checkpoint and per-phase timings. See [Build 8 acceptance](docs/BUILD8.md). Build 8 passed 15/15 self-test steps and 526/526 warm ScaleExample steps (260 hits, 2.556 s); tester confirmed output 3072. Build 9 adds append-only stage journaling, 1,024-source StressExample, expanded 2,048-source app manifest limit, and ordered CMake library-target conversion. See [Build 9 acceptance](docs/BUILD9.md). Build 9 device validation pending.

## Existing validated self-test
A single offline device suite exercises:
- SDK/access preflight and Clang resource headers.
- Expected syntax-error diagnostics and a following successful compile.
- Four cold source compilations: C, C++20 (libc++), Objective-C, Objective-C++.
- Cold Mach-O link for iOS arm64, followed by device-platform/load-command validation.
- SHA-256 hashes of the objects.
- Incremental demonstration: update a C++ macro, rebuild only math.cpp, confirm the other three object hashes were unchanged. This is **in-session object reuse**, NOT a persistent dependency-aware cache.
- A second LLD link; checks iOS (not simulator), ARM64, executable type and bounded signature load command. It does not cryptographically verify signing.
- IPA packaging, SHA-256 digest and export.
- Per-step duration and progress in report.json written atomically, detailed build.log, device RAM/processor and thermal state, export diagnostics even on failure. Incomplete runs can leave a report with running status, but automatic resumption is not implemented.
- Normal installation requires a separate valid signing step (e.g. Feather). No JIT execution is included.

## Preferred first bootstrap: macOS or Codemagic
The macOS script adapts the pinned Linux LLVM recipe to Apple's host toolchain and uses the installed Xcode iPhoneOS SDK. It does not redistribute the SDK. It retains a separate build tree per Xcode/SDK/host/adapter combination and supports ccache. On Codemagic choose the manual `recompkit-bootstrap` workflow (Xcode 26.4 / M2), with no credentials or signing setup for the unsigned/ad-hoc output. The first LLVM build is substantial and can exceed the runner's 120-minute job cap; a persistent local Mac can resume the same tree. No auto-trigger is configured.

    J=3 ./scripts/bootstrap-macos.sh

A manual GitHub workflow is also available on macos-15, whose installed Xcode is detected at run time. The GitHub macOS bootstrap succeeded in run #8 (50540348500), including the early SDK import regression checks. Codemagic remains a separate, unverified path unless validated independently. Provide your own authorized SDK folder separately for the app on iPad. Neither workflow exports Apple SDK files. On real release distribution, publish corresponding source and notices in accordance with upstream licenses.

## Alternative bootstrap: Linux / WSL
Install clang, clang++, lld (including ld64.lld), cmake, ninja, GNU make, Python 3, git, curl, tar/xz and sufficient disk/RAM; select suitable versions for LLVM 22. Supply an authorized iPhoneOS SDK from your Xcode environment (not a simulator SDK), preserving symlinks if permitted. SDK acquisition is separate. The script does not download Apple SDKs.

    J=2 ./scripts/bootstrap-linux.sh /path/to/iPhoneOS.sdk

Use a persistent filesystem; avoid paths with spaces for upstream Makefile compatibility. The Linux/WSL wrapper build may still need adaptation to SDK or toolchain; the GitHub macOS path has been validated. To package already-built upstream use:

    ./scripts/package-linux.sh /path/to/iPhoneOS.sdk /path/to/ios-compiler

Output: dist/RecompKit-0.8.0-build10-bootstrap.ipa. Sign it using your usual tool before installing. The bootstrap includes Clang resource headers, not the Apple SDK. Copy your authorized entire SDK folder to Files > On My iPad > RecompKit > SDK (aliases: iPhoneOS-SDK, iPhoneOS.sdk). Tap **Load SDK from RecompKit folder** in build 9. This uses the SDK in place and bypasses the document picker. SDKSettings.json must be directly inside the folder. Browse SDK folder remains optional. No game data or certificates are included.

## One-pass device acceptance checklist
1. Install bootstrap IPA, launch with JIT off; confirm the title shows build 9. Copy the SDK into RecompKit’s Documents folder in Files and tap Load SDK from RecompKit folder. Check the log for SDK selected.
2. Enable airplane mode, keep app foreground, tap Run compiler self-test.
3. On success export LocalTest.ipa and diagnostics. Sign/install using Feather. Launch and verify **Compiled locally: 84** (cold build was 42; the incremental build changed one source).
4. On failure export diagnostics, even if IPA creation failed. If the process crashes, retrieve the newest Documents/Builds folder report.json/build.log via Files. Do not retry immediately if a linker failure occurred; restart the app.
5. The generated app must actually run before calling this milestone passed. **Passed on 2026-12-19.** The project manifest and normal cache hits/header invalidation also passed on build 5. Build 7 checks native archives, larger projects and cache recovery; general CMake remains a future milestone.

## Host regression checks
    python3 -m unittest discover -s tests -p 'test_*.py' -v
    for f in scripts/*.sh; do bash -n "$f" || exit; done

See docs/ROADMAP.md, docs/VALIDATION.md, docs/THIRD_PARTY.md and Copilot review instructions. GPL-3.0 source with upstream attribution; distribute corresponding source when distributing compiled builds.
