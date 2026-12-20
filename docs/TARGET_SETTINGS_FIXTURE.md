# Manifest schema 2: target settings acceptance

The bundled `TargetSettingsExample` is separate from the existing schema-1 ScaleExample and StressExample. It contains four app translation units and two ordered static library targets (Left and Right, each two C sources). Shared includes have priority over target includes. Each target has its own include directory, macro overrides/additions and optimization. The source deliberately fails if a target-specific setting leaks into the app or if shared include order changes.

## Device test (after Apple preflight and integrated IPA build)

Back up local files first. The app installs the sample only if its folder does not already exist. Use an unmodified new sample and unchanged SDK, compiler binary and source paths. Do not clear the production cache automatically. A repeated earlier run using the same build and path may already have the entries.

| Run | Change | Hits | Misses | Passed stages | Signed screen |
|---|---|---:|---:|---:|---:|
| Cold | Initial sample, empty fixture cache | 0 | 8 | 22 | 624 |
| Warm | None | 8 | 0 | 22 | 624 |
| Optimization | Left optimization `"0"` → `"2"` | 6 | 2 | 22 | 624 |
| Define | Keep Left optimization at `"2"`, change Left `RK_TARGET_VALUE` from `"2"` to `"3"` | 6 | 2 | 22 | 648 |
| Warm after change | None | 8 | 0 | 22 | 648 |

Use Files to edit only the specified field in `Projects/TargetSettingsExample/recompkit.json`; leave the Right target and shared fields unchanged. Export report.json and stages.ndjson for every run. Each archive must report exactly two objects. In the two changed runs only the two `Object: left/part_*.c` stages should miss; the four app and two right objects should hit. Verify per-object counter deltas in the journal and the screen separately; total counts alone cannot prove target isolation. Existing cache entries can affect the expected hit/miss results, without invalidating the fixture itself.

The host regression test compiles and links the C/C++ subset with separate archives, checks expected numerical output, and models per-source flag/preprocessed-content identity. UIKit/Foundation sources, actual RecompKit cache behavior, Mach-O, and signed device execution are not covered by that host test.
