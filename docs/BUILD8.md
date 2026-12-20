# RecompKit 0.6.0 (build 8) acceptance

## Build 7 device baseline (2026-12-20)
- ScaleExample warm build: 260/260 hits, 526/526 steps, 2.676 s wall, 2.450 s CPU, peak sampled physical footprint 272.44 MiB and RSS 162.7 MiB. Both generated archives contained 128 objects. Final IPA 83,998 bytes.
- SourceLibraryExample exported archive: 1,408 bytes; two ARM64 iOS relocatable objects, indexed symbols _rk_library_factor and _rk_library_base.
- ResumeExample after repair: 12 hits, 1 miss, 13 completed objects, 30/30 steps, 0.779 s wall, zero store failures. This verifies recovery after source-error repair, not forced OS termination. Screen output for these exact reports was not independently verified.

## Test build 8 on-device
Back up SDK and Projects first, especially if your installer requires deleting the old app. Install the new signed bootstrap, confirm build 8 and load your own SDK. The fixtures are not overwritten on update.

1. Run compiler self-test: expect the isolated 8-byte LRU test to report index_directory_scans=1 and index_matches_disk=true.
2. Open Projects, long-press ScaleExample and choose **Test stop after 12 objects**. Expect status stopped, stop_reason checkpoint_test, completed_translation_units=12 and no exportable IPA. With an empty cache expect 12 misses and 12 writes.
3. Tap ScaleExample normally. With an otherwise empty cache and unchanged SDK, paths, compiler and source, expect 12 hits, 248 misses, 260 completed and IPA success.
4. Repeat unchanged. Expect 260 hits, two generated archives and IPA. Sign and launch the sample to verify 3072 (unmodified fixture).
5. For each of steps 2–4 export diagnostics. Compare wall duration, CPU, peak footprint, phase_seconds, outside_stage_seconds and cache_index (directory_scans=1, matches_disk=true). The index uses one initial listing; final independent comparison is an additional listing. Byte counts cover indexed objects, not total physical disk consumption.
6. Optional: while a longer build runs, tap Stop after current stage. Stop occurs before the next stage, not inside Clang/LLD. If the last stage has already started and succeeds, the output may complete normally. Rerun to reuse committed cache objects.
7. For actual forced process termination recovery, use a separate test run and retain its interrupted diagnostics. Cooperative checkpoints do not simulate abrupt process death.

## Limits
Cache index is scoped to one serial build; do not run two writers or externally edit its directory. No guarantee of recovery from arbitrary filesystem mutation or power loss. Checksum validation and staging remain enabled; invalid entries are repaired on subsequent successful compilation. Stores stage and verify one object (up to 64 MiB) before evicting committed objects. This may temporarily exceed the 512 MiB committed-object budget; a failure during subsequent eviction or publication can still lose cache entries, which are rebuildable. Untracked files, checksum and filesystem metadata overhead are not included in the object-byte budget. No parallel compilation, arbitrary CMake execution, automatic background builds or new signing behavior. New performance claims require measured device results.
