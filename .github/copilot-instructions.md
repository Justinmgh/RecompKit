# RecompKit review instructions
- Native iPadOS ARM64 host, no JIT, subprocesses, shell or emulation on device.
- ioscc calls are serialized, use a dedicated stack >= 8 MiB, and must never overlap. A linker crash may poison the process; report restart required.
- Never assume full CMake compatibility. Compile fixture C++ + ObjC, link, package, export, re-sign and run before building a scheduler.
- Do not fetch or commit redistributed Apple SDKs, certificates, game binaries, or private credentials. SDK import is user-controlled.
- Pin dependencies; report upstream attribution and supply corresponding source for distributed GPL builds.
- Review Objective-C ARC, launch lifecycle, security-scoped folders, archive path handling, linker flags, memory limits, durable logs and offline verification.
- Tests must distinguish Linux host tests from actual iPad hardware validation. No claims of passing an unrun build.
- Version 0.2 adds a single device suite with cold and incremental links, intentional diagnostic, four language modes, report.json checkpoints, structural Mach-O inspection, and final 84 test. Verify all C/ObjC linkage and SDK symbols on real iPadOS. In-session object reuse is not a persistent cache. Diagnose failing stages individually without requesting one new bootstrap per test.
