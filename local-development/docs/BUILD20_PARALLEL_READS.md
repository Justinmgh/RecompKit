# Build 20 (0.18.0): bounded parallel read operations

Build 19 installed with stable app ID and the user confirmed the SDK
and projects remain. The native repeat-update and large fixture
measurement are not independently confirmed. Build 20 retains
dev.recompkit.selfhost18 and manifest name RecompKit18.

The two read-only phases eligible for concurrency are:
- imported static library ARM64 indexed archive checks and SHA-256;
- hashing ordered member bytes for the archive cache key (>=32 members).
A portable synchronous pthread pool distributes unique indexes with an
atomic counter. The caller participates. Thread creation failure falls
back to available workers. All results are published on the caller in
input order; first failure is deterministic by input index. The
Objective-C adapter uses independent retained per-index result slots
and per-task autorelease pools. Archive keys and link order are unchanged.
Invalid static libraries refuse the build; unavailable archive hashes
bypass the archive cache as before.

Automatic mode permits at most two read workers for >=8 tasks, and
only when the existing live headroom/thermal/low-power policy permits.
The existing compiler and linker gate, cache mutations, journal/JSON
updates and packaging remain serial. There is NO concurrent compilation.
Storage permits serial vs automatic read checks and remembers selection
in app preferences. The default is automatic. No new builds are triggered.
Metrics: read_batch_count, read_batch_jobs, read_batch_parallel_jobs,
read_batch_max_workers, static_library_read_seconds,
archive_member_hash_seconds. Worker counts are available participants,
not measured simultaneous CPU usage. benchmark-reports.py can summarize
these fields when supplied same-build, same-project completed reports.
No speedup is asserted without iPad measurements.

## Device checks
1. Build/import in Build19, sign and update same app ID (do not uninstall).
   SDK auto-load and previously stored projects must remain.
2. Run compiler self-test, expected signed demo 84.
3. Build RKScaleLarge (387 sources, 3 source archives) and run signed
   output; expected 26048, Resources OK. On a fresh compiler cache,
   387 cold misses; a warm unchanged build expects 387 cache hits if
   entries retained; 3 archive hits expected if archive cache retained.
   read_batch_jobs should include 385 archive member hashes.
4. To compare I/O, warm once. In Storage use serial read checks; build
   RKScaleLarge and export diagnostics. Switch to automatic, rebuild
   unchanged, export diagnostics. Same conditions; no cache clearing
   between measured runs. Effective compiler workers must remain 1.
   read_batch_max_workers should be 1 for serial, 1 or 2 automatic.
   Repeat/compare medians if needed; don't infer speedup if noisy.
5. The self-host project provides a heavier static-library check
   (162 external .a archives); optionally repeat after build20 using
   serial/automatic mode. Report static_library_read_seconds.
   A known invalid archive must stop validation before link.
6. Reimport update ZIP should be idempotent and preserve original.

179 host unittest cases passed; new native C tests cover exact-once
tasks, worker limits, creation failure fallback, ordered errors,
and concurrent real C archive parser validation of synthetic ARM64
Mach-O archives. Foundation adapter, device performance and native
self-host build still require iPad verification. No cloud actions or
Copilot sessions started. Full parallel Clang/LLD remains a separate
engineering milestone.
