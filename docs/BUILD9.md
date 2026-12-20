# RecompKit 0.7.0 (build 9) acceptance
## Verified build 8 baseline
On iPadOS 27.4, SDK 18.2, LLVM 22.1.8: compiler self-test 15/15, 1.528 s. ScaleExample resumed with 12 hits and 248 misses (log); warm build 526/526 passed, 260/260 hits, one initial cache listing and matching final disk stats, 2.556334 s wall, 2.338242 CPU s, sampled physical footprint 245.95 MiB, IPA 83,998 bytes. Tester confirmed signed launch output 3072. Forced OS termination remains unverified. Time outside measured stages was 1.284163 s. These are individual device runs, not a statistical benchmark.
## One device test session
Back up SDK and Projects before installation, particularly if your signer requires deleting the old app. Confirm build 9.
1. Load SDK; run compiler self-test; export full report, log and stages.ndjson. All 15 steps must pass, LocalTest screen 84 after signing.
2. Run ScaleExample twice unchanged; verify final warm report has 260 hits, zero misses, 526 stages, 1052 journal records, 3072 on signed launch. Compare seconds, report_snapshot_writes, journal_write_seconds, report_snapshot_seconds, preprocessed_hash_seconds and outside_stage_seconds. A new compiler binary invalidates old cache keys. Compare medians of repeated warm trials if measuring speed reliably.
3. Long press StressExample and select Test stop after 12 objects. Then tap normally and repeat normally. With an initially empty project cache: 12 misses then 12 hits/1012 misses then 1024 hits. Expect four 255-member libraries; successful signed app displays 12240. Object names and fixture paths are distinct from ScaleExample.
4. Force-quit RecompKit during a separate longer cold build (e.g. after changing a source in a backed-up test copy). Obtain interrupted Builds folder from Files. The final complete journal record may be start or finish; a torn trailing line can be ignored by the reader. Reopen, load SDK, rerun unchanged project; existing verified objects should be reused. This is restart-based recovery, not mid-compiler resumption.
5. On a host run `python3 scripts/read-build-journal.py /path/to/stages.ndjson`. A successful build has matching journal start/finish records for all steps. The report remains a full JSON snapshot on normal completion, failure and cooperative stop. During execution it can lag by up to 63 finished stages; use the journal and build.log for precise interrupted-stage diagnosis. Journaling flushes each record to the OS but is not a power-loss durability guarantee. No JIT required for compilation.
6. After exporting desired reports and products, open Storage. With more than three completed runs, the explicit Delete older finished builds action should remove only eligible older UUID folders. Keep the latest three completed runs, the currently displayed diagnostics/output, all running/interrupted or unreadable reports, and unrelated folders. Completed failures and cooperative stops count as finished; export them first if needed. No automatic deletion or cleanup of interrupted runs. Retention uses the final report modification time and conservatively skips reports larger than 16 MiB.

## Host CMake converter
Example: from a host-generated compile database, run
```
python3 scripts/manifest-from-compdb.py /path/to/project /path/to/build \
  --name Sample --bundle-id dev.example.sample \
  --library-target 'Engine=engine/*' --library-target 'Utility=utils/*' \
  --exclude 'tests/*'
```
Patterns are explicit, ordered and disjoint. Both --exclude and --library-target use Python fnmatch-style patterns over the complete relative path; * can match across / (including nested directories). All sources still require compatible shared options; unmatched files form the app; empty targets or overlaps are rejected. For a standalone archive use --product-type static_library (no framework or archive dependencies). No commands from the database are executed. This is not a full CMake generator or dependency graph.
## Limits
2048 app translation units total, up to 32 ordered source archives of at most 512 members each; standalone archive max 512. The 512 MiB committed-object cache budget is unchanged. No parallel LLVM calls, no preprocessor shortcut that could reuse stale headers. Report snapshot time excludes final snapshot write; journal write time excludes serialization, and outside-stage time includes other operations. New timings and speedup require on-device measurement.
