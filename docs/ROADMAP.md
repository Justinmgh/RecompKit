> **Primary priority:** complete repeatable on-device builds before general-purpose feature expansion. See [iPad build independence gates](IPAD_BUILD_INDEPENDENCE.md). Existing milestones below remain the validation history and secondary roadmap.

# Milestones
0. Verify embedded LLVM and license; pin dependency.
1. **Passed (2026-12-19, v0.2.1 build 4):** device bootstrap, direct local SDK folder access, four-language build, Mach-O, exported IPA, signed launch confirmed by tester. 14/14 suite steps passed in 1.54 s. Airplane-mode/JIT-toggle state was not independently recorded.
2. **Passed on tested fixture (v0.3.0 build 5) — Manifest v1:** local project folders, structured allowlisted build options, explicit sources, path validation; no arbitrary shell actions.
3. **Validated for normal cold/warm builds and header invalidation (v0.3.0 build 5):** preprocessed-content object cache, compiler/SDK/flag identity, checksum validation and atomic cache entries. 4 hits on unchanged rebuild; 3 hits / 1 miss after header edit; signed app displayed 96 (tester confirmation). Forced-interruption recovery and large workloads require additional device testing.
4. **Validated on the build 6 warm 36-source sample:** process CPU, sampled RSS/footprint, thermal state, duration, IPA size, volume free bytes and cache stats. The current upstream wrapper explicitly disallows concurrent calls, so start serial; only enable parallel compiler contexts after isolation/reentrancy is demonstrated.
5. **Initial indexed static archive import implemented in build 6; tester confirmed LibraryExample output 108.** Archive-specific log not supplied; warm LargeExample report independently confirms 36/36 cache hits, 0.734 s total. Build 7 implements indexed archive creation and ordered source-library targets (device logs confirm archive generation, 260-object warm reuse and source-error repair); next prebuild reusable authorized iOS libraries: SDL3, glslang, SPIRV-Tools, FFmpeg and others; import MoltenVK framework. No game files bundled.
6. BO3 integration: host-generated manifest from CMake, Objective-C++, C++20, framework packaging and weak-linked SDK calls; compare output with established CI. Keep original pipeline intact.
7. Project import, private Git access with least privilege, security-scoped SSD workspace; test disconnects and storage limits.
8. **Initial restricted host compile database converter implemented in build 6.** Explore CMake configure compatibility without subprocesses; unsupported commands must fail clearly.
9. iPhone tests, UI polish, profiling, distribution and source/license review.

## Build 7 scope
- Standalone static archive output and ordered same-project source targets; no cross-project dependency graph yet.
- 260-translation-unit example with two generated libraries; failure/retry fixture with 13 sources; isolated tiny-budget device cache-policy self-test. Apple linker preflight and on-device acceptance required before considering these validated.
- Completed object reuse remains restart-by-rerunning, never a mid-invocation resume. No concurrent compiler calls.

## Build 8 scope
- One in-memory cache index per serial build, verified restores, LRU updates and independent final disk statistics.
- Cooperative stage-boundary stop; deterministic 12-object checkpoint via project context menu; per-phase timing and outside-stage overhead.
- Build 8 passed 15/15 self-test and 526/526 warm project stages; 260/260 hits, 2.556 s, 245.95 MiB sampled footprint; tester confirmed output 3072. Forced process termination remains unverified. CMake flag subset merged; no parallel compiler invocations enabled.

## Build 9 scope
- Append-only per-stage journal with periodic full JSON snapshots and final report; host journal inspection.
- Separate timing for preprocessed hashes and diagnostic writing; unchanged content hashing for correctness.
- 2,048 total app sources, maximum 512 members per archive, 1,024-source stress project with four ordered archives.
- Explicit ordered library-target patterns and standalone archive product in restricted host compile-database converter; no arbitrary commands or automatic CMake dependency discovery.
- Build 9 Apple preflight and bootstrap passed; 1,024-source warm device build passed and tester confirmed signed StressExample and TargetSettingsExample outputs. See VALIDATION.md for open device acceptance items. Compiler concurrency remains a separate research task.

## Stop/go criteria
Milestone 1's installed device-generated IPA gate is satisfied for the tested iPad and sample. Do not generalize to other devices, SDKs or projects without testing. Do not promise parallel builds or background operation until proven. SDK import is a real risk: provider access, headers, symlinks, version, runtime stubs and license terms. A runtime may require compiler-rt builtins later. LLD recovery may require app restart. No JIT is necessary for generating files; JIT execution is out of scope. Signing is a separate step, not a bypass.

## Batched test strategy (v0.2)
The first installable bootstrap should verify compilation of four language modes, expected diagnostic failure, serial recovery, two linker invocations, object reuse, SHA-256, structural device-Mach-O validation, final IPA packaging, export and installation in one pass. Stop on failure to avoid unsafe use of a poisoned compiler/linker. Reports are checkpointed per step so a crash can identify the last active operation. The cold executable is not separately installed; the final installed 84 result demonstrates integration. Future builds should group independent non-risky features, isolate regressions via step-level logs and avoid repeated cloud LLVM re-builds by persisting the upstream build directory.


## Build 10 milestone: on-device self-hosting passed
The tester confirmed the complete self-host loop on iPadOS on 2026-12-20. The locally built compiler produced a new four-language example with four cache misses, all 12 stages passed and the signed installed result displayed 84. See VALIDATION.md for evidence and limitations.

## Next general build-system milestones (Build 11 candidate)
- Treat the self-built compiler and original bootstrap as separate reference installations; preserve the SDK and export diagnostics. Keep LLVM serial.
- Audit real CMake-generated compile databases and link plans rather than guessing flags. Add narrowly scoped structured settings for forced includes, target-specific compilation and required numerical/architecture options only after validating their semantics.
- Test reusable, indexed ARM64 iOS dependency archives and system library linking. Preserve archive ordering and reject unsupported inputs with precise diagnostics.
- Extend generic multi-product framework creation and bundle layout (framework outputs, resource destinations, rpaths, plist metadata) with original synthetic test fixtures. Existing support imports prebuilt frameworks; it does not yet build arbitrary framework targets.
- Add a reproducible manifest/export preflight for a representative large original C++ test project; verify cold and warm builds, link correctness, signed launch, cache behavior, storage and peak memory. General CMake configuration, shell commands, generated assets and signing remain separate concerns; do not silently claim compatibility.
- Prefer local self-host updates over cloud builds. Verify the updated app independently before replacing the known-good version.
