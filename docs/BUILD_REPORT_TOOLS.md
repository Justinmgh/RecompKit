# Offline build acceptance and benchmark comparison

Use these host-side Python 3 tools after exporting the report and stage journal from RecompKit. Put each unmodified exported `report.json` and `stages.ndjson` in its own local folder. Do not mix exports from different runs. The tool does not launch a compiler, change the cache, sign an application or contact external services.

## Build 9 acceptance

```sh
python3 scripts/verify-build.py verify /exports/self-test --case suite --artifact /exports/LocalTest.ipa
python3 scripts/verify-build.py verify /exports/scale-warm --case scale-warm
python3 scripts/verify-build.py verify /exports/checkpoint --case stress-checkpoint
python3 scripts/verify-build.py verify /exports/resumed --case stress-resume
python3 scripts/verify-build.py verify /exports/stress-warm --case stress-warm
python3 scripts/verify-build.py verify /exports/interrupted --case interrupted
```

| Case | Expected completed sources | Hits / misses | Stages | Archive members |
|---|---:|---:|---:|---|
| suite | not a project | n/a | 15 | n/a |
| scale-warm | 260 | 260 / 0 | 526 | 2 × 128 |
| stress-checkpoint | 12 of 1024 | 0 / 12 | 25 | none |
| stress-resume | 1024 | 12 / 1012 | 2056 | 4 × 255 |
| stress-warm | 1024 | 1024 / 0 | 2056 | 4 × 255 |

Checkpoint/resume expectations require an initially empty fixture cache and unchanged inputs. A failure is useful diagnostic evidence, not necessarily a compiler bug (e.g. a previously cached fixture). Do not clear the production cache automatically. The checker verifies terminal stage sequence, exit codes, counters, journal completeness, and reported archive/cache/Mach-O results. It allows a stale prefix for a nonterminal snapshot and identifies the last journal stage. A nonterminal snapshot alone does not prove that the OS killed the app.

Provide the exact original pre-signing IPA with `--artifact` to independently compare its byte count and SHA-256. A re-signed IPA is expected to differ. Without this option, output integrity is **reported, not independently verified**. Neither report consistency nor SHA-256 establishes cryptographic signature validity, a real signed launch, fixture screen output or a particular device model. Still manually confirm the signed LocalTest (84), ScaleExample (3072), and StressExample (12240) outputs.

CLI JSON output includes explicit accepted/errors, journal/IPA-check flags, sampled peaks, wall/CPU/phase times; exit 0 = selected checks passed, 1 = evidence did not match expectations, 2 = missing or malformed input. No implicit artifact path is taken from the JSON report.

## Repeated warm-build performance

Record at least three independent warm runs per build on the same physical iPad, with unchanged source/header bytes, SDK, OS, compiler version, manifest and nominal thermal state. Export every run separately.

```sh
python3 scripts/verify-build.py compare --case scale-warm --legacy-report-only \
  --baseline /exports/build8-a /exports/build8-b /exports/build8-c \
  --candidate /exports/build9-a /exports/build9-b /exports/build9-c
```

The optional legacy switch accepts missing journals only for builds 1–8, never for Build 9+. Each group must use one build number; duplicate reports, differing benchmark metadata, non-nominal thermal state, and failed acceptance checks are rejected. Compare medians, minimum/maximum and percentage differences for metric fields present in all runs. The comparison cannot verify that source/header bytes were unchanged or that the physical device was identical; operator-controlled conditions still matter. The sampled footprint is not a continuous peak. Small differences are descriptive, not statistical significance or proof of a performance regression.

Run the host regression fixtures with `python3 -m unittest discover -s tests -p test_build_verification.py -v`. The test reports are synthetic, modeled on the device writer and fixtures; no new device runs are claimed.

## Schema-2 TargetSettingsExample

For the separate bundled two-target fixture (see TARGET_SETTINGS_FIXTURE.md), use:

```sh
python3 scripts/verify-build.py verify /exports/target-cold --case target-cold
python3 scripts/verify-build.py verify /exports/target-warm --case target-warm
python3 scripts/verify-build.py verify /exports/target-opt --case target-left-change
python3 scripts/verify-build.py verify /exports/target-define --case target-left-change
python3 scripts/verify-build.py verify /exports/target-final --case target-warm
```

All cases expect 22 stages, eight translation units and two two-member archives. For cold and warm runs every object must respectively miss or hit. For both left-target edits the journal must show exactly the two left object misses; all other objects must hit. The checker derives per-object counter deltas directly from each matching journal start/finish pair (not just the final totals). It cannot establish that the intended manifest field was the only external change, or verify the signed screen value.
