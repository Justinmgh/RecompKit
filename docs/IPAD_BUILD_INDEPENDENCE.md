# Primary goal: independent on-device builds

Priority is a complete, repeatable native iPadOS build pipeline on the target iPad, with GitHub used for source control rather than routine compilation. Do not equate an isolated fixture build with real project compatibility, or claim independence from all external tools before proving it.

## Gate A — validate the integrated compiler
- Integrate Build 9 source changes, run the standalone Apple preflight, then build one bootstrap IPA if required. The Linux integration suite passed 108/108 at the tested source revisions; Apple preflight and bootstrap passed on commit 80f6dcd. The StressExample warm report/journal passed all 2,056 stages with 1,024 cache hits; tester confirmed signed StressExample (12240) and TargetSettingsExample (624) screen outputs. The host verifier repair passed 109/109 tests. Other device acceptance items remain open; see VALIDATION.md.
- Install without losing SDK/Projects. Run the compiler self-test, stress cold/warm/checkpoint, schema-2 target settings and recovery checks. Collect report/journal/IPA hashes. Sign and launch the original fixtures.
- Keep compiler calls serial. Reuse verified objects, do not skip preprocessing based on timestamps.

## Gate B — full application build entirely on iPad
- Choose a representative original or authorized multi-target project. Inventory its actual compile database, source count, generated sources, include/define/optimization settings, required flags, archives and frameworks, link dependencies, resources and packaging. Mark unsupported features explicitly.
- Produce a normalized manifest from a known-good configuration once, with all generated inputs available locally. Do not require a cloud runner for each subsequent build; initially a host may prepare configuration if required.
- Prioritize only blocking gaps: supported compiler flags/standards, dependency archive generation, ordered link arguments, framework/resource packaging, source limits and SDK symbol compatibility. Keep raw shell commands disabled.
- Build dependency archives locally once, then compile/link/package the representative app on iPad. Validate its signed launch; edit one source, rebuild, and verify cache reuse. Repeat from a cold project and after interruption. Record whether external configuration or signing is still needed.

### Next batched delivery (Build 10 candidate)
- Inventory actual compile commands, source groups, SDK flags, generated headers and ordered dependencies, using the read-only converter `--audit` to collect command blockers before writing a manifest. Review link and packaging requirements separately. Do not enable generic flags or silently drop settings to force conversion.
- Prepare an original/authorized application with at least two dependency archives, C/C++/Objective-C++ and real resources. Implement only proven blocking gaps, with bounded declared inputs and path validation. Export reusable dependencies rather than rebuilding the compiler. Keep manifest v1/v2 fixtures compatible.
- Combine dependent code and tests into one integration checkpoint. Run all host checks and one standalone Apple preflight before at most one manual bootstrap; use the existing device IPA for tests that do not need new code. Do not merge until the corresponding acceptance criteria pass.
- Device acceptance in one session: clean build, signed launch, single-source change, cache hit delta, unchanged rebuild, interruption/restart, offline build with preloaded SDK/inputs. Record exact outstanding configuration/signing dependencies. Prioritize correctness over parallel compilation and preprocessor skipping.

## Gate C — repeatable configuration and dependency builds
- Remove any recurring dependence on host-generated files/manifest conversion by adding narrowly scoped declarative configuration/import mechanisms and reusable dependency metadata. Keep deterministic inputs; support project imports/exports and external storage as needed, but test disconnects and safety.
- Verify representative cold and incremental builds with networking disabled when all inputs/SDK/toolchain are already local. Signing and installation may still require an authorized signer or separate workflow.
- Optimize the measured bottlenecks only after the end-to-end build works. General CMake, parallel LLVM, and UI polish are not prerequisites unless the actual project demonstrates a blocker.

## Gate D — toolchain self-hosting (separate milestone)
- Investigate building/updating RecompKit application sources with the existing embedded compiler and locally available prebuilt compiler libraries. Rebuilding the LLVM toolchain itself is a distinct, much larger dependency/build-system problem. Do not require LLVM to be rebuilt for each RecompKit UI or feature update.
- Keep a working signed bootstrap and rollback path. An on-device self-update is not a signing bypass.

Success: repeatable, complete on-device application builds and signed launch without a GitHub Actions/Codemagic compilation run per change. Self-hosting of the compiler and complete independence of signing/configuration are tracked separately.
