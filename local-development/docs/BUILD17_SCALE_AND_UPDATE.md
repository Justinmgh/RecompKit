# Build 17 (0.15.0) — large projects, update diagnostics, CMake inventory

Build 16 device: installed; SDK 18.2 loaded, Projects lists valid
SelfHostProject-Build16 (8 sources, 162 libraries). User-provided
manifest, main.m and rk_zip_import.h match exactly. Repeat import
erroneously refused instead of reporting already applied. Root cause
within the scan/path comparison has not been proven on iPad. Build 17
verifies the existing exact destination directly (manifest digest,
every updated source digest, and manifest input validation), avoiding
comparison of path strings from different APIs. Reports the precise
manifest/source/input error when existing target is invalid. No overwrite.
The old target/base scanning rules remain for other folders.

## Parallel-readiness instrumentation
Actual Clang and LLD calls remain serialized behind the existing gate.
At each completed stage record advisory worker capacity, histogram,
and observed min/max using headroom, thermal state, low-power mode
and CPU count. These are boundary samples and heuristic limits,
not certified safe concurrency or speed measurements. Unknown capacity
means one. No worker threads or speculative compilation are enabled.

## CMake host preparation
The read-only File API planner now includes per-compile-group source
counts, languages, raw compile fragments, include/define counts and exact
link-fragment roles. Unsupported known languages block the plan. It
does not run CMake, remove flags or claim compatible link semantics.
Host utilities are separate from iPad runtime. CMake configuration is
still external; arbitrary CMake execution is not implemented.

## Acceptance
1. Import Build17 update directly in Build16 with exact Build16 source
   project in Projects or Imports. No auto-build; Build16 remains.
2. Build SelfHostProject-Build17, sign and install separately. Load SDK,
   run compiler self-test, expected signed demo result 84.
3. In Build17, copy its full source project into Projects (if not already
   there; app sandbox separation remains). Re-import Build17 ZIP:
   Already applied: Build 17. No copied project/build. Inconsistent
   destination must be refused with precise reason.
4. Import RKScaleLarge.zip directly via Import ZIP. Build and sign/run.
   Fresh cache: 387 object misses, 3 archive misses, expected 26048
   plus Resources OK. Repeat unchanged: 387 hits and 3 archive hits
   if retained within the 512 MiB cache. Optional edit generated/factor.h
   from 7 to 8 (only Math changes): 259 object hits, 128 misses,
   2 archive hits, one miss; expected 26176. Restore 7 afterward.
   Report must show effective_workers=1, capacity histogram with
   one sample per completed stage, min/max in [1,4].
5. Export named report/log/journal. Measure cold/warm; no speedup claimed.

164 local tests passed. Native Linux C++20 compile/archive/link of the
387-unit fixture (host stand-in for UIKit entry) returned 26048; after
rebuilding Math with edited header returned 26176. CMake executable
not present in this environment, so planner tested against synthetic
File API documents; actual configured iOS CMake and native iPad builds
remain to be validated. No GitHub Actions or Copilot.
