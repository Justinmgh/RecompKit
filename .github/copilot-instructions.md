# RecompKit review instructions
- Native iPadOS ARM64 host, no JIT, subprocesses, shell or emulation on device.
- ioscc calls are serialized, use a dedicated stack >= 8 MiB, and must never overlap. A linker crash may poison the process; report restart required.
- Never assume full CMake compatibility. Compile fixture C++ + ObjC, link, package, export, re-sign and run before building a scheduler.
- Do not fetch or commit redistributed Apple SDKs, certificates, game binaries, or private credentials. SDK import is user-controlled.
- Pin dependencies; report upstream attribution and supply corresponding source for distributed GPL builds.
- Review Objective-C ARC, launch lifecycle, security-scoped folders, archive path handling, linker flags, memory limits, durable logs and offline verification.
- Tests must distinguish Linux host tests from actual iPad hardware validation. No claims of passing an unrun build.
- Version 0.2 adds a single device suite with cold and incremental links, intentional diagnostic, four language modes, report.json checkpoints, structural Mach-O inspection, and final 84 test. Verify all C/ObjC linkage and SDK symbols on real iPadOS. In-session object reuse is not a persistent cache. Diagnose failing stages individually without requesting one new bootstrap per test.

# AI-credit-efficient workflow (Copilot Pro, limited monthly quota)
Goal: maximum progress per AI credit without lowering quality, security, stability or required tests. These rules never override the project rules above.
- Read only files and code areas relevant to the task; use targeted searches. Do not repeat full-repository analyses; reuse known architecture and docs (README, docs/ROADMAP.md, docs/VALIDATION.md).
- Prefer small, focused changes; batch related changes and tests into one run. Run the smallest relevant local tests first.
- Do not start builds or CI workflows unless needed and authorized. Report recurring blockers early instead of looping on fixes.
- Leave roadmap, architecture decisions and task distribution to ChatGPT; focus on the assigned implementation, tests and reviews.
- Warn the owner before clearly expensive tasks (large refactors, broad audits, many-agent workflows) when this can be estimated.
- Keep answers and handoffs short; avoid repeated summaries. Handoff format:
  COPILOT HANDOFF / Task / Status / Branch / Commit / PR / Implemented changes / Test results / Remaining issues / Recommended next steps / AI Credits consumed (if available)
