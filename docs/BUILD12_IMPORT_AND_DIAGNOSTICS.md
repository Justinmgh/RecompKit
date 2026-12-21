# Build 12 candidate (0.10.0) — imports, diagnostics and resource policy

Build 11 remains the rollback baseline. Its self-build and RKExtended runtime
results 42/43 are recorded in BUILD11_EXTENDED_SETTINGS.md; the exact edited
and warm cache counters have not been independently measured.

## Native changes

- Every new report includes a UUID run_id, project_folder and execution_policy.
- Export diagnostics shares named copies such as
  RKExtended-2026-12-21T21-16-00Z-<UUID>-report.json. The original report.json,
  build.log and stages.ndjson stay unchanged for retention and tools.
  If a timestamp cannot be parsed, name and UUID still identify the export.
  The share copies are cleaned after the activity completes.
- Build history (navigation bar, newest ten finished runs) can export previous
  runs after restarting. It does not change the selected IPA or clear cache.
  Interrupted runs remain in Files, not in this finished-history list.
- The worker-limit estimate uses the smaller of physical memory and available
  process memory, reserves 1 GiB and assumes 512 MiB/worker, capped at 4 and
  active CPUs. Unknown capacity, low power, or thermal state fair or worse
  reduces the suggestion to 1. This is a conservative **heuristic** only.
  Actual workers = 1 in every case. The in-process compiler lock, serial
  journal and object cache remain unchanged.

## Automatic CMake dependency discovery (host only)

Read an existing CMake File API codemodel-v2 JSON, selecting the exact
configuration and app. Example:

    python3 scripts/plan-cmake-import.py /path/to/codemodel-v2-....json --config Release --app MyApp

The planner walks reachable dependency IDs, loads the referenced target
JSONs, inventories compile-group sources and generated inputs and provides
candidate archive ordering (dependents before dependencies). It rejects
cycles, unresolved dependencies, mismatched identities and unsafe JSON
filenames; unsupported target types, ambiguous source ownership, excessive
library targets and unsupported names produce explicit blockers. The input
must be from a trusted configuration; it is read only, never executed.
CMake dependencies can be build-order-only and do not establish link
semantics. No paths or generated source freshness are validated, and no
manifest is emitted. Use the existing preflight-cmake-project.py to compare
the selected source sets with compile_commands.json and review link inputs.
No CMake interpreter is embedded in the iPad app.

## Device acceptance (single batch)

1. Retain Build 10 and Build 11. Duplicate the existing self-host project,
   use the two changed files (main.m and rk_worker_policy.h) and Build 12
   manifest. Build using Build 11, sign/install separately.
2. Launch Build 12, confirm title build 12, load authorized SDK. Run compiler
   self-test and verify the installed result 84.
3. Build fresh RKExtended on Build 12, sign/install: 42, Resources OK,
   Metal available. Rerun unchanged: 3 cache hits, 0 misses. Change
   config/core.h RK_CORE 2->3: result 43, 2 hits, 1 miss. Restore afterward.
4. Export diagnostics directly from Build 12; verify filenames include
   project and full run UUID. Compare report run_id with filename.
   Restart Build 12; open Build history and select an older RKExtended
   run; verify exported data identifies that run, not the most recent.
5. Check report execution_policy.effective_workers=1 and parallel_enabled=false.
   The advisory cap must remain 1..4 and never be represented as actual workers.
6. Build a larger existing original fixture (RKMultiTarget if available),
   validate output and compare cold/warm timing, memory peaks and source counts.
   Do not extrapolate resource usage to much larger projects.

Host tests: 130 Python unittest cases including a compiled C test of
the advisory function and JSON planner regressions. Native UIKit export
and history flows and real Apple SDK integration were not executable on
the Linux host. The CMake CLI is not installed here; planner tests use
controlled File API JSON fixtures rather than live CMake output.
No cloud build or Copilot session is required. No runtime parallelism enabled.


## Partial device acceptance — 2026-12-21

User-provided report(7).json, build(7).log and stages(4).ndjson
identify RecompKit 0.10.0 build 12, project RKExtended, run
E0EFF401-FC9C-433C-AF4A-F899723ECBFF, started 21:43:16 UTC
(22:43:16 CET). All 11 stages passed; 22 journal records with finish steps
matching the report. Wall time 0.488886 s, 3/3 translation units, 2 cache
hits (app/check.cpp and app/main.mm), 1 miss and 1 write (core/core.cpp).
Core archive regenerated and ARM64 executable linked, validated and packaged.
Justin reports that the first run accidentally used RK_CORE=3. Thus
the order of header values is reversed relative to the original test plan;
the observed cache pattern is correct for a previously uncached Core header
variant regardless of whether it is 2 or 3. Exact current header contents
and the signed runtime result of this specific run remain unverified.

New report metadata run_id and project_folder present; execution_policy
effective_workers=1, parallel_enabled=false, advisory_worker_limit=4,
available-memory sample 12856589304 bytes. This is not a measured safe
parallel worker limit. Warm 3/3 hit run, history selection, unique export
filenames, standalone self-test 84 and specific output launch remain open.


### Additional device acceptance — cold/warm build and history export

User pasted the unchanged RKExtended rerun log: all three object stages
(app/check.cpp, app/main.mm, core/core.cpp) report cache hit with exit 0;
all 11 stages passed. No matching full warm report or journal was supplied;
do not infer exact wall time. The 305 ms Objective-C++ preprocess remains
a significant optimization target despite cache reuse.

Following the requested restart/history test, Justin uploaded three
uniquely named historical diagnostic exports for run
4D53B95E-B533-4FA9-8A5F-C91D476F5734, 2026-12-21 21:39:41 UTC
(22:39:41 CET), RecompKit 0.10.0 build 12, project RKExtended.
Filename project, UTC timestamp and UUID agree with the report; the UUID
is different from the subsequent edited run E0EFF401-FC9C-433C-AF4A-F899723ECBFF.
All 11 steps passed, 22 journal records with finish steps matching the
report, 3/3 translated, 0 hits / 3 misses / 3 writes; 1.089331 s wall time.
Advisory limit 4, effective workers 1, parallel disabled.
This is the original cold build and demonstrates correct historical run
selection and named diagnostic export in the requested workflow. Device
restart itself is not separately instrumented. The edited build time is
0.488886 s (55.1% lower than the cold build; single observed runs only).
The Build 12 cache and diagnostic acceptance gates pass. Standalone
self-test 84 and specific Build 12 signed runtime result are still not
independently documented.
