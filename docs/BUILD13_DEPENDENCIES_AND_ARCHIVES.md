# Build 13 candidate (0.11.0)

Baseline: Build 12 self-hosted, cold and warm cache runs, header invalidation
and named historical exports all passed on device. Justin also confirmed the
Build 12 compiler self-test displayed 84. Specific Build 12 RKExtended signed
runtime result was not independently supplied.

## Dependency inventory — safe preparatory phase

The original preprocessing and content-keyed object cache remain the
authority. Each source first attempts Clang -E plus -MD -MF <private depfile>
-MT rk-input. If that driver invocation fails, the original preprocessing
arguments are retried and depfile capture is disabled for subsequent sources
in the current build. A malformed/missing depfile does not change object
correctness. No timestamps, dependency list, or inventory can bypass the
preprocessor. This is intentionally not a preprocessing speedup yet.

The bounded C parser accepts a single Make dependency rule, whitespace,
escaped spaces/hash/backslash/colon, $$ and line continuations (LF/CRLF).
Unknown syntax, 1 MiB inputs exceeded, >8192 entries or >4096-byte tokens
are refused. Report per-TU dependency counts and bounded relative project
paths (max 256 per unit, 2048 globally, max 256 characters/path); SDK and
toolchain counts are separated. Relative/external paths are not assumed
project-local. This is instrumentation, not a complete include search
fingerprint; it does not prove that newly created shadow headers, volatile
macros or directory/symlink changes are detected without preprocessing.

## Indexed archive cache

Archives with >=32 members attempt reuse, sharing the existing 512 MiB
verified cache budget and 64 MiB per-entry limit. Keys use a separate
domain, installed compiler binary SHA, and the ordered exact member SHA-256
values. The writer emits ordinal deterministic member names. Restore uses
the existing verified byte-copy mechanism and rechecks ARM64 iOS archive
format/index/member count before use. On miss it regenerates and attempts
to store, with separate hit/miss/write/failure/bypass counters. Smaller
archives are always regenerated. Cache failures must not suppress a valid
build (unless a bad restored file cannot be removed). The actual speed
benefit is unmeasured; the hash/validation overhead may exceed archive
creation on small or fast projects. Always relink and package.

## Resource sampling and performance analysis

For every completed stage, record process headroom (iOS API), thermal
state, low-power mode, min sampled available memory and max sampled thermal
state. These are boundary samples, not continuous or guaranteed peaks;
zero headroom is not proof of actual memory exhaustion. Real compiler
workers remain 1, protected by the same serial gate. No parallel runtime
implementation or autonomous thermal stop is enabled.

Host-only benchmark-reports.py compares explicitly labelled successful
reports for the same manifest, compiler, SDK, OS and app build; it rejects
duplicate run IDs and inconsistent counters and reports median/min/max.
Labels and source/device equality are not independently validated.
The CMake import planner now reports native size-limit blockers (2048
total TUs, 512 per archive) and reviewable --target-deps suggestions.
No CMake execution or automatic unsupported-flag removal.

## Batch device acceptance

Retain previous installed versions. Duplicate SelfHostProject-Build12,
replace main.m and rk_project_build.h, add rk_depfile.h, replace only
manifest identity (Build 13, version 0.11.0, unique bundle ID). Build
with Build 12, sign separately, load SDK and run self-test (84).

1. Fresh RKExtended: result 42, then unchanged 3 hits, edit core.h 2->3:
   2 hits/1 miss, result 43. Check dep inventory includes config/core.h
   for core/core.cpp only; SDK/toolchain deps may vary. Core archive
   bypasses archive cache (one member). Expect capture 3/3, or explicitly
   documented driver fallback; missing inventory is not a cache gate.
2. Fresh RKMultiTarget (included; generated/factor.h baseline 7):
   cold 99 object misses, 3 archive misses, expected result 1904.
   Unchanged: 99 object hits, 3 archive hits if retained.
   Edit generated/factor.h factor 7->8: 67 object hits/32 misses,
   2 archive hits/1 miss (Math), result 1936. Archive outputs SHA for
   unchanged targets must match the cold run. Restore header afterward.
3. Export diagnostics by unique name for above cold/warm/changed runs.
   Report/journal must agree; verify resource samples and actual worker=1.
   Compare phase times; if archive caching costs more, revise policy.
   Sign and run at least the cold and edited fixture outputs.

140 local Python unittest cases pass, including the actual C depfile
parser and worker policy compiled on Linux. Native Objective-C/UIKit,
Clang driver depfile behavior on iPad, archive-cache integration and
performance remain untested here. No cloud build or Copilot session.


## Device evidence — 2026-12-21 (edited RKMultiTarget)

Justin confirmed separate Build 13 installation. Report(8).json,
build(8).log and stages(5).ndjson identify RecompKit 0.11.0 / build 13,
RKMultiTarget run FC21D789-44DF-4738-9FFF-AB83D047D399, started
22:09:06 UTC (23:09:06 CET). Status passed_project_build. All 205
stages exit 0; 410 ordered journal start/finish records agree with
report and final counters.

- 99/99 TUs, 67 hits / 32 misses / 32 writes, no cache store failures.
  Journal deltas show exactly the 32 Math TUs missed, all others hit.
- 2 archive hits (Engine 33 members, Data 32), 1 archive miss and write
  (Math 32), no archive cache store failure or bypass.
- All 99 dependency inventories captured, no unavailable or driver
  fallback. Exactly the 32 Math units list generated/factor.h.
  app/main.mm lists 2 project paths, 1187 SDK and 24 toolchain inputs.
- Wall time 0.924047 s; preprocess 0.478774 s; object 0.173310 s;
  archive 0.010802 s; link 0.069994 s. Peak sampled footprint 136594488
  bytes; minimum sampled headroom 12748471240 bytes; max thermal state 0.
  Actual workers 1, parallel disabled.
- Expected edited runtime result 1936; not supplied yet. Cold/warm
  logs and archive SHA comparison against the cold run are pending.
  The archive cache worked functionally; its ~10.8 ms phase does not
  yet establish a speed win for these small archives. Do not compare
  different build variants as controlled benchmarks.


### Edited runtime and warm-device acceptance

Justin confirmed the header test was performed in reverse order (8 -> 7).
Screenshot at 23:13 CET shows RKMultiTarget Result: 1904, Resources: OK,
as expected with RK_FACTOR=7.

The uniquely named warm-run diagnostics identify build 13, run
7CCD80CE-5A19-4140-997A-0C89BE39F941, started 22:16:59 UTC (23:16:59 CET).
All 205 stages exit 0; ordered journal records and final counters agree.
99/99 object hits, 3/3 archive hits, 0 misses, writes or store failures.
All three archive SHA-256 values equal the previous edited-run values.
Dependency capture 99/99, no fallback. Wall 0.811810 s, a 12.15% reduction
relative to the edited run (not a controlled archive-specific benchmark).
Phase: preprocess 0.457155 s; object
0.086256 s; archive 0.008630 s; link 0.073495 s.
Sampled peak physical footprint 180962360 bytes, minimum headroom
12704332744 bytes, max thermal 0, effective workers 1.
No full cold-run report supplied; a warm signed launch and standalone
Build 13 self-test (84) are not separately documented. Header/archival
correctness and warm cache gates pass. Preprocessing remains dominant
(~56.3% of warm wall time). Archive timing must be measured against
uncached generation before claiming a benefit.
