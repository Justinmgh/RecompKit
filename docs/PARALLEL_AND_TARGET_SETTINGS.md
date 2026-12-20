# Prerequisites: parallel compilation, preprocessing shortcuts, per-target settings
No concurrent compiler calls are enabled. Follow-up source inspection at the pinned upstream commit [68c641b](https://github.com/mezyqq/ios-compiler/blob/68c641b8a7463012ed04e6ca486a3bbdf10d23e9/ioscc.cpp) confirms global option resets, installation/removal of LLVM fatal-error handlers, process-wide crash-recovery toggles, shared diagnostic streams and an unsynchronized static linker failure flag. The upstream header explicitly prohibits concurrency. This is a source review of the wrapper, not a complete LLVM audit or runtime proof.

## Parallel LLVM calls (blocked)
Required before any enablement, in order:
1. Audit upstream `ioscc_cc` for process-global state: LLVM `cl::opt`/`ManagedStatic`, `llvm_shutdown`, cwd changes, `errs()/outs()` or fd redirection (`dup2` of stdout/stderr used for build.log), `exit()`/`abort()` paths, static `argv` copies, locale/env use. A global fd redirect alone makes concurrent log capture incorrect.
2. A process-wide mutex now serializes `invoke()` (src/main.m) as defence in depth. It does not make upstream reentrant or protect unrelated future calls outside invoke.
3. Per-thread stacks ≥ 8 MiB (current build thread is 16 MiB) and a memory budget: measure peak footprint per TU (ScaleExample serial peak 246 MiB sampled) before choosing N on 12 GB; honour `NSProcessInfo` thermal state.
4. Deterministic merge: results stored by source index, cache index (`RKObjectCacheSession`) is single-writer and unsynchronised, so cache stores must stay on one thread (workers only compile; the coordinator restores/stores).
5. Journal/report writes stay on the coordinator; `stages.ndjson` assumes strictly alternating start/finish records, so parallel stages need per-worker lanes or a changed reader.
6. Linker (`ioscc_ld`) stays serial; a crash can poison the process (app restart).
The source audit already found process-global state, so a two-worker A/B is not an immediate next step. Keep all compiler calls serial until upstream isolation or an independently validated reentrant wrapper is available.

## Preprocessing shortcuts (unsafe unless negative lookups are tracked)
Warm builds spend ~64% of time in `-E` (0.467 of 0.734 s, build 6). Skipping it on an unchanged source requires proving no header input changed. A depfile of opened headers is insufficient: a newly created header earlier in the include path, a changed `-I` order, `__has_include`, `__DATE__/__TIME__`, environment and SDK changes all alter the result without touching a listed file. A safe direct mode needs: hash of source + full flag set + compiler hash, hashes of every header opened, and the list of probed-but-missing paths (re-`lstat`ed on reuse). Cheaper safe wins: avoid writing `.pp` to disk (needs wrapper support), avoid double-hashing, keep `-E` for correctness. Do not add mtime heuristics.

## Per-library-target compiler settings
Manifest v1 shares optimization/includes/defines across all targets; loader requires exactly `name`+`sources` per target and the converter rejects divergent per-file settings. Proposed v2 (needs coordination, touches `rk_project.m`/`rk_project_build.h`): optional per-target `include_dirs`, `defines`, `optimization` validated with the same limits; cache keys already include the full flag set, so no invalidation changes are needed. Keep the converter group-wise: derive settings per `--library-target` and reject divergence only within a group.

## Manifest schema 2 (implemented, Foundation parts not yet run on Apple)
- `schema` may be 1 or 2. Schema 1 is unchanged: library targets have exactly `name` and `sources`.
- Schema 2 targets may add `optimization`, `include_dirs` (appended after the shared ones) and `defines` (override/add to the shared ones). Validation and limits are shared with the top level.
- The effective flags of every source feed the existing object cache key (`-O` level, `-I`, `-D`), so no key change is needed; changing a target setting invalidates only that target's objects.
- Converter: `--per-target-settings` (requires `--library-target`) groups sources and emits schema 2. Settings must be uniform inside each group; a target may not drop app includes or defines. Without the flag, divergent settings are still rejected.
- Verification: Python converter tests (Linux). `tests/project_driver.m` loader cases and the build-driver change are **not executed** here; the macOS preflight must run them. No device test.
