#!/usr/bin/env python3
"""Offline RecompKit report acceptance and repeated warm-build comparisons."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import statistics
import sys

_spec = importlib.util.spec_from_file_location(
    "rk_journal", Path(__file__).with_name("read-build-journal.py"))
journal = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(journal)

MAX_REPORT_BYTES = 16 * 1024 * 1024
COUNTERS = ("cache_hits", "cache_misses", "cache_writes",
            "cache_store_failures", "completed_translation_units")
CASES = {
    # name, sources, completed, hits, misses, archive sizes, stages
    "target-cold": ("RKTargetSettingsExample", 8, 8, 0, 8, [2,2], 22),
    "target-warm": ("RKTargetSettingsExample", 8, 8, 8, 0, [2,2], 22),
    "target-left-change": ("RKTargetSettingsExample", 8, 8, 6, 2, [2,2], 22),
    "multi-cold": ("RKMultiTarget", 99, 99, 0, 99, [32,32,33], 205),
    "multi-warm": ("RKMultiTarget", 99, 99, 99, 0, [32,32,33], 205),
    "multi-math-change": ("RKMultiTarget", 99, 99, 67, 32, [32,32,33], 205),
    "large-cold": ("RKScaleLarge",387,387,0,387,[128,128,129],781),
    "large-warm": ("RKScaleLarge",387,387,387,0,[128,128,129],781),
    "large-header-change": ("RKScaleLarge",387,387,259,128,[128,128,129],781),
    "xl-warm": ("RKScaleXL",771,771,771,0,[256,256,257],1549),
    "scale-warm": ("RKScaleExample", 260, 260, 260, 0, [128, 128], 526),
    "stress-checkpoint": ("RKStressExample", 1024, 12, 0, 12, [], 25),
    "stress-resume": ("RKStressExample", 1024, 1024, 12, 1012, [255]*4, 2056),
    "stress-warm": ("RKStressExample", 1024, 1024, 1024, 0, [255]*4, 2056),
}
SUITE_STAGES = [
    "SDK and compiler resource preflight",
    "Isolated cache eviction and clear policy",
    "Expected syntax-error diagnostic",
    *["Cold compile: " + name for name in ("helper.c", "math.cpp", "main.m", "bridge.mm")],
    "Cold link ARM64 device executable", "Inspect cold Mach-O",
    "Hash all four cold object files",
    "Incremental demo: rebuild only math.cpp (6 to 12)",
    "Verify three reused objects and one changed object",
    "Repeat linker with incremental objects",
    "Validate final Mach-O (iOS device, ARM64, signature command)",
    "Package final IPA",
]
METRICS = ("seconds", "cpu_seconds", "outside_stage_seconds",
           "preprocessed_hash_seconds", "report_snapshot_seconds",
           "journal_write_seconds", "peak_sample_physical_footprint_bytes",
           "peak_sample_resident_bytes", "output_bytes", "report_snapshot_writes",
           "journal_records", "journal_bytes", "stage_samples", "stage_telemetry_seconds", "progress_notifications")
TERMINAL = ("passed_project_build", "passed_build_suite", "failed", "stopped")


def load_report(path):
    with Path(path).open("rb") as file:
        raw = file.read(MAX_REPORT_BYTES + 1)
    if len(raw) > MAX_REPORT_BYTES:
        raise ValueError("report exceeds 16 MiB")
    try:
        report = json.loads(raw, parse_constant=journal.reject_constant,
                            parse_float=journal.finite_float)
    except RecursionError:
        raise ValueError("report nested too deeply") from None
    journal.check_nesting(report)
    if not isinstance(report, dict) or type(report.get("schema")) is not int or report["schema"] != 1:
        raise ValueError("expected schema-1 report")
    return report


def nonnegative(value):
    return type(value) in (int, float) and 0 <= value <= 1e30


def count(value):
    return type(value) is int and value >= 0


def reported_true(value):
    # Build 9 boxes an Objective-C logical expression as integer 0/1.
    # Accept only JSON true or the exact integer 1, never truthy strings/floats.
    return value is True or (type(value) is int and value == 1)


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def inspect(report, records, case, artifact=None):
    """Return audit results, never assume that the signed app actually ran."""
    errors = []
    def require(ok, message):
        if not ok:
            errors.append(message)

    status = report.get("status")
    steps = report.get("steps")
    if not isinstance(steps, list) or len(steps) > 8192:
        raise ValueError("invalid report steps")
    for step in steps:
        if not isinstance(step, dict) or not isinstance(step.get("name"), str):
            raise ValueError("invalid report step")
        state = step.get("status")
        if state not in ("running", "passed", "failed"):
            raise ValueError("invalid report step status")
        if state != "running":
            require(nonnegative(step.get("seconds")), "invalid duration: " + step["name"])
            code = step.get("exit_code")
            require(type(code) is int and (code == 0) == (state == "passed"),
                    "invalid exit code: " + step["name"])
    require(status in (*TERMINAL, "running"), "unknown report status")
    if records is not None:
        actual = records["steps"]
        terminal = status in TERMINAL
        if terminal:
            require(not records["discarded_partial_tail"], "terminal report has torn journal tail")
            require(steps == actual, "terminal report and journal stages differ")
            require(not actual or actual[-1]["status"] != "running", "terminal report has open stage")
            require(type(report.get("journal_records")) is int and
                    report["journal_records"] == 2 * len(actual), "journal record count differs")
            for key in COUNTERS:
                if key in report:
                    require(records["counters"].get(key) == report[key], "journal counter differs: " + key)
        else:
            require(len(steps) <= len(actual), "snapshot ahead of journal")
            for i, step in enumerate(steps[:len(actual)]):
                if step["status"] == "running" and i == len(steps)-1:
                    require(step["name"] == actual[i]["name"], "open snapshot stage differs")
                else:
                    require(step == actual[i], "snapshot prefix differs")
    if case == "interrupted":
        require(status == "running", "expected nonterminal snapshot (not proof of process death)")
        require(records is not None, "interrupted inspection needs journal")
    else:
        expected_status = ("stopped" if case == "stress-checkpoint" else
                           "passed_build_suite" if case == "suite" else "passed_project_build")
        require(status == expected_status, "expected " + expected_status)
        require(all(s["status"] == "passed" for s in steps), "not all expected stages passed")
        require(nonnegative(report.get("seconds")), "missing or invalid wall time")
        if case == "suite":
            require([s["name"] for s in steps] == SUITE_STAGES, "wrong self-test stage sequence")
            require(report.get("reused_objects") == 3, "expected three reused objects")
            policy = report.get("cache_policy_test")
            require(isinstance(policy, dict) and policy.get("index_matches_disk") is True
                    and policy.get("index_directory_scans") == 1, "cache-policy test did not pass")
        else:
            name, total, completed, hits, misses, sizes, stages = CASES[case]
            manifest = report.get("manifest")
            require(isinstance(manifest, dict) and manifest.get("name") == name, "wrong fixture")
            if isinstance(manifest, dict):
                sources = manifest.get("sources")
                targets = manifest.get("library_targets")
                if (isinstance(sources, list) and all(isinstance(v, str) for v in sources)
                    and isinstance(targets, list)
                    and all(isinstance(t, dict) and isinstance(t.get("name"), str)
                            and isinstance(t.get("sources"), list)
                            and all(isinstance(v, str) for v in t["sources"]) for t in targets)):
                    all_sources = sources + [v for t in targets for v in t["sources"]]
                    require(len(all_sources) == total and len(set(all_sources)) == total,
                            "manifest source count differs")
                    expected = ["Project and compiler preflight"]
                    for source in all_sources[:completed]:
                        expected += ["Preprocess: " + source, "Object: " + source]
                    if case != "stress-checkpoint":
                        expected += ["Create static library: " + t["name"] for t in targets]
                        expected += ["Link project ARM64 executable", "Validate project executable", "Package project IPA"]
                    require([s["name"] for s in steps] == expected, "wrong project stage sequence")
                else:
                    require(False, "invalid manifest source lists")
            for key, value in (("translation_units", total), ("completed_translation_units", completed),
                               ("cache_hits", hits), ("cache_misses", misses), ("cache_writes", misses),
                               ("cache_store_failures", 0)):
                require(count(report.get(key)) and report[key] == value, f"expected {key}={value}")
            require(len(steps) == stages, f"expected {stages} stages")
            require(sum(s["name"].startswith("Object: ") for s in steps) == completed, "wrong object-stage count")
            require(sum(s["name"].startswith("Preprocess: ") for s in steps) == completed, "wrong preprocessing-stage count")
            libs = report.get("built_libraries", {})
            require(isinstance(libs, dict) and all(isinstance(v, dict) and count(v.get("objects")) for v in libs.values())
                    and sorted(v["objects"] for v in libs.values()) == sizes, "wrong generated archive member counts")
            index = report.get("cache_index")
            require(isinstance(index, dict) and index.get("available") is True
                    and reported_true(index.get("matches_disk")) and index.get("directory_scans") == 1,
                    "cache index unavailable or differs from disk")
            if case.startswith("target-"):
                require(isinstance(manifest, dict) and manifest.get("schema") == 2, "expected schema-2 fixture")
                object_names = [s["name"]
                                for s in steps if s["name"].startswith("Object: ")]
                left = {"Object: left/part_0.c", "Object: left/part_1.c"}
                right = {"Object: right/part_0.c", "Object: right/part_1.c"}
                require(left | right <= set(object_names), "missing target fixture objects")
                expected_deltas = []
                for name in object_names:
                    miss = case == "target-cold" or (case == "target-left-change" and name in left)
                    expected_deltas.append(dict(name=name,cache_hits=int(not miss),cache_misses=int(miss)))
                require(records is not None and records.get("object_deltas") == expected_deltas,
                        "object cache hit/miss transitions do not match target expectation")
            if case.startswith(("multi-","large-")):
                # Pin the tested fixture, including target order and effective
                # settings; aggregate counter totals alone are insufficient.
                fixture_spec = importlib.util.spec_from_file_location(
                    "rk_multi_fixture", Path(__file__).with_name("prepare-cmake-fixture.py"))
                fixture = importlib.util.module_from_spec(fixture_spec)
                fixture_spec.loader.exec_module(fixture)
                large = case.startswith("large-")
                if large:
                    fixture.COUNT=128
                    fixture.NAME="RKScaleLarge"
                    fixture.BUNDLE_ID="dev.recompkit.scalelarge"
                expected_manifest = fixture.manifest()
                require(isinstance(manifest, dict) and all(
                    manifest.get(k) == v for k, v in expected_manifest.items())
                    and manifest.get("static_libraries", []) == []
                    and manifest.get("embedded_frameworks", []) == []
                    and manifest.get("product_type", "app") == "app",
                    "multi-target fixture manifest or settings differ")
                archive_counts = ({"Engine":129,"Math":128,"Data":128} if large else {"Engine":33,"Math":32,"Data":32})
                if large:
                    expected_archive_misses={"large-cold":3,"large-warm":0,"large-header-change":1}[case]
                    require(report.get("archive_cache_hits")==3-expected_archive_misses and
                            report.get("archive_cache_misses")==expected_archive_misses,"unexpected archive cache transitions")
                require(isinstance(libs, dict) and set(libs) == set(archive_counts)
                        and all(isinstance(libs[k], dict) and libs[k].get("objects") == v
                                for k, v in archive_counts.items()),
                        "wrong multi-target archive identities")
                require(report.get("resource_files") == 1 and report.get("resource_bytes") == 12,
                        "unexpected fixture resource inventory")
                object_names = ["Object: " + p for p in expected_manifest["sources"]]
                object_names += ["Object: " + p for target in expected_manifest["library_targets"]
                                 for p in target["sources"]]
                expected_deltas = []
                for object_name in object_names:
                    miss = case in ("multi-cold","large-cold") or (case in ("multi-math-change","large-header-change") and object_name.startswith("Object: math/"))
                    expected_deltas.append(dict(name=object_name, cache_hits=int(not miss), cache_misses=int(miss)))
                require(records is not None and records.get("object_deltas") == expected_deltas,
                        "object cache hit/miss transitions do not match multi-target expectation")
            if case == "stress-checkpoint":
                require(report.get("stop_reason") == "checkpoint_test" and report.get("checkpoint_limit") == 12,
                        "expected cooperative stop after 12 objects")
                require(not report.get("output_filename"), "checkpoint unexpectedly has output")

    if status in ("passed_project_build","passed_build_suite") and "stage_samples" in report:
        require(count(report["stage_samples"]) and report["stage_samples"]==sum("process_after" in s for s in steps),
                "stage sample count differs")
        require(count(report.get("progress_notifications")) and 0<report["progress_notifications"]<=len(steps),
                "invalid progress notification count")
        require(nonnegative(report.get("stage_telemetry_seconds")),"invalid stage telemetry duration")
        if reported_true(report.get("detailed_stage_metrics")):
            require(report["stage_samples"]==len(steps),"detailed metrics missing stage samples")
    if status=="passed_project_build" and "preprocess_audit" in report:
        audit=report["preprocess_audit"]
        buckets=("new","fingerprint_changed","same_fingerprint_same_output","same_fingerprint_different_output","unavailable")
        require(isinstance(audit,dict) and audit.get("mode")=="shadow_only_no_skips"
                and all(count(audit.get(k)) for k in buckets)
                and sum(audit[k] for k in buckets)==report.get("translation_units"),
                "inconsistent preprocess shadow audit counters")

    if status=="passed_project_build" and "closed_preprocess" in report:
        closed=report["closed_preprocess"]
        keys=("eligible","hits","misses","bypassed","writes","store_failures","trace_rejected","driver_fallbacks",
              "input_changes","sample_checks","sample_mismatches","cold_reference_checks","reference_mismatches")
        valid=isinstance(closed,dict) and all(count(closed.get(k)) for k in keys)
        require(valid,"invalid closed preprocessing counters")
        if valid:
            require(closed["eligible"]==closed["hits"]+closed["misses"],"closed preprocessing eligibility mismatch")
            require(closed["writes"]<=closed["misses"] and closed["sample_mismatches"]<=closed["sample_checks"],
                    "closed preprocessing inconsistent writes/sample counters")
            require(closed["hits"]==report.get("dependency_units_reused"),"closed preprocessing reused trace count mismatch")
            if reported_true(closed.get("enabled")):
                require(closed["eligible"]+closed["bypassed"]==report.get("translation_units"),"closed preprocessing coverage mismatch")
            else:
                require(not any(closed[k] for k in keys),"disabled closed preprocessing has activity")
            dep_keys=("dependency_units_captured","dependency_units_unavailable","dependency_units_reused")
            require(all(count(report.get(k)) for k in dep_keys) and
                    sum(report[k] for k in dep_keys)==report.get("translation_units"),"dependency capture/reuse coverage mismatch")

    artifact_checked = False
    if status in ("passed_project_build", "passed_build_suite"):
        require(valid_hash(report.get("ipa_sha256")), "missing IPA SHA-256")
        macho = report.get("macho")
        require(isinstance(macho, dict) and macho.get("platform") == 2
                and macho.get("signature_command_present") in (1, True), "missing reported iOS Mach-O validation")
        size = report.get("output_bytes")
        require(count(size) and size > 0, "missing or invalid IPA size")
        if artifact is not None:
            # Hash only the explicit input, never resolve a path from the report.
            digest = hashlib.sha256()
            actual_size = 0
            limit = size if count(size) else 0
            with Path(artifact).open("rb") as file:
                for block in iter(lambda: file.read(1024 * 1024), b""):
                    actual_size += len(block)
                    if actual_size > limit:
                        break
                    digest.update(block)
            artifact_checked = actual_size == size and digest.hexdigest() == report.get("ipa_sha256")
            require(artifact_checked, "artifact size or SHA-256 differs")
    elif artifact is not None:
        require(False, "no IPA expected for this status")

    metrics = {k: report[k] for k in METRICS if nonnegative(report.get(k))}
    phase = report.get("phase_seconds", {})
    if not isinstance(phase, dict):
        raise ValueError("invalid phase metrics")
    metrics.update({"phase_" + k: v for k, v in phase.items() if nonnegative(v)})
    for key in ("cache_before", "cache_after", "cache_index"):
        section = report.get(key)
        if isinstance(section, dict):
            for field in ("bytes", "entries", "evictions", "directory_scans"):
                if count(section.get(field)):
                    metrics[key + "_" + field] = section[field]
    return {"case": case, "accepted": not errors, "errors": errors,
            "report_status": status, "report_stages": len(steps),
            "journal_stages": len(records["steps"]) if records is not None else None,
            "journal_last_stage": records["last_stage"] if records is not None else None,
            "discarded_partial_tail": records["discarded_partial_tail"] if records is not None else None,
            "journal_checked": records is not None, "artifact_checked": artifact_checked,
            "signed_launch_verified": False, "metrics": metrics}


def read_run(folder, case, legacy=False, artifact=None):
    folder = Path(folder)
    report = load_report(folder / "report.json")
    path = folder / "stages.ndjson"
    # Only older builds can use the explicit report-only compatibility mode.
    # A missing Build 9+ journal is a diagnostic failure, not a legacy export.
    build = report.get("app_build")
    legacy_allowed = legacy and isinstance(build, str) and build in tuple(str(i) for i in range(1,9))
    records = journal.read_journal(path,include_object_deltas=case.startswith(("target-", "multi-", "large-"))) if path.exists() or not legacy_allowed else None
    return report, inspect(report, records, case, artifact)


def compare(baseline, candidate, case, legacy=False):
    """Require matching workload metadata; source bytes/device identity remain operator-controlled."""
    seen = set()
    reference = None
    timing_semantics = set()
    groups = []
    for folders in (baseline, candidate):
        rows = []
        builds = set()
        for folder in folders:
            report, result = read_run(folder, case, legacy)
            if not result["accepted"]:
                raise ValueError(f"{folder}: " + "; ".join(result["errors"]))
            fingerprint = hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            if fingerprint in seen:
                raise ValueError("duplicate report across benchmark groups")
            seen.add(fingerprint)
            fields = ("manifest", "sdk", "compiler", "os", "physical_memory_bytes",
                      "active_processors", "thermal_start", "thermal_end")
            signature = {key: report.get(key) for key in fields}
            if any(value is None for value in signature.values()):
                raise ValueError("missing benchmark environment metadata")
            if signature["thermal_start"] != 0 or signature["thermal_end"] != 0:
                raise ValueError("benchmark must begin and end in nominal thermal state")
            if reference is None:
                reference = signature
            elif signature != reference:
                raise ValueError("benchmark environment or manifest differs")
            build = report.get("app_build")
            if not isinstance(build, str) or not build:
                raise ValueError("missing app build")
            builds.add(build)
            timing_semantics.add(report.get("phase_timing_semantics","legacy stage timing"))
            rows.append(result["metrics"])
        if not rows or len(builds) != 1:
            raise ValueError("each group must contain runs from exactly one build")
        groups.append((rows, next(iter(builds))))
    before, after = groups
    keys = sorted(set.intersection(*(set(row) for row in before[0]+after[0])))
    if len(timing_semantics)>1:
        keys=[k for k in keys if not k.startswith("phase_") and k!="outside_stage_seconds"]
    stats = {}
    for key in keys:
        left = [r[key] for r in before[0]]
        right = [r[key] for r in after[0]]
        a, b = statistics.median(left), statistics.median(right)
        stats[key] = {"baseline_median": a, "candidate_median": b,
                      "baseline_range": [min(left), max(left)],
                      "candidate_range": [min(right), max(right)],
                      "change_percent": (b/a-1)*100 if a else None}
    return {"case": case, "baseline_build": before[1], "candidate_build": after[1],
            "baseline_runs": len(before[0]), "candidate_runs": len(after[0]),
            "metrics": stats, "limitations": [
                "Use the same physical device and unchanged source/header bytes.",
                "Sampled memory is not a continuous peak; wall-time changes are descriptive.",
                "Phase and outside-stage comparisons omitted when timing semantics differ.",
                "At least three independent runs per build are recommended.",
                "No signed launch or statistical significance is demonstrated."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("folder", type=Path)
    verify.add_argument("--case", required=True, choices=["suite", "interrupted", *CASES])
    verify.add_argument("--artifact", type=Path)
    verify.add_argument("--legacy-report-only", action="store_true", help="explicitly allow missing journals for builds 1–8")
    comp = sub.add_parser("compare")
    comp.add_argument("--case", required=True, choices=["scale-warm", "stress-warm", "target-warm", "multi-warm", "large-warm"])
    comp.add_argument("--baseline", nargs="+", required=True, type=Path)
    comp.add_argument("--candidate", nargs="+", required=True, type=Path)
    comp.add_argument("--legacy-report-only", action="store_true")
    args = parser.parse_args()
    try:
        if args.command == "verify":
            _, result = read_run(args.folder, args.case, args.legacy_report_only, args.artifact)
        else:
            result = compare(args.baseline, args.candidate, args.case, args.legacy_report_only)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result.get("accepted", True) else 1
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Build evidence rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
