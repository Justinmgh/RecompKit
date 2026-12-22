import importlib.util
import json
import pathlib
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(filename, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fixture = load("prepare-cmake-fixture.py", "verify_fixture")
verifier = load("verify-build.py", "verify_multi")


def evidence(case, swap=False):
    m = fixture.manifest()
    source_paths = m["sources"] + [p for t in m["library_targets"] for p in t["sources"]]
    names = ["Project and compiler preflight"]
    for path in source_paths:
        names += ["Preprocess: " + path, "Object: " + path]
    names += ["Create static library: " + t["name"] for t in m["library_targets"]]
    names += ["Link project ARM64 executable", "Validate project executable", "Package project IPA"]
    steps = []
    records = []
    counters = dict(cache_hits=0, cache_misses=0, cache_writes=0, cache_store_failures=0,
                    completed_translation_units=0)
    for i, name in enumerate(names):
        start = {"name": name, "status": "running"}
        finish = {"name": name, "status": "passed", "seconds": .01, "exit_code": 0}
        records.append(dict(step_index=i, event="start", step=start, counters=counters.copy()))
        if name.startswith("Object: "):
            miss = case == "multi-cold" or (case == "multi-math-change" and name.startswith("Object: math/"))
            if swap and name in ("Object: math/unit_00.cpp", "Object: data/unit_00.cpp"):
                miss = not miss
            counters["cache_misses" if miss else "cache_hits"] += 1
            counters["cache_writes"] += int(miss)
            counters["completed_translation_units"] += 1
        records.append(dict(step_index=i, event="finish", step=finish, counters=counters.copy()))
        steps.append(finish)
    report = dict(schema=1, app_build="10", status="passed_project_build", manifest=m,
                  translation_units=99, seconds=2.1, steps=steps, journal_records=len(records),
                  built_libraries={t["name"]: {"objects": len(t["sources"])} for t in m["library_targets"]},
                  cache_index={"available": True, "matches_disk": 1, "directory_scans": 1},
                  resource_files=1, resource_bytes=12, ipa_sha256="0"*64, output_bytes=100,
                  macho={"platform": 2, "signature_command_present": 1}, **counters)
    return report, records


class MultiBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)

    def verify(self, report, records, case):
        (self.root / "report.json").write_text(json.dumps(report))
        (self.root / "stages.ndjson").write_text("".join(json.dumps(r) + "\n" for r in records))
        _, result = verifier.read_run(self.root, case)
        return result

    def test_all_cases(self):
        for case in ("multi-cold", "multi-warm", "multi-math-change"):
            with self.subTest(case=case):
                result = self.verify(*evidence(case), case)
                self.assertTrue(result["accepted"], result)
                self.assertFalse(result["signed_launch_verified"])

    def test_same_total_wrong_target(self):
        case = "multi-math-change"
        report, records = evidence(case, swap=True)
        self.assertEqual((report["cache_hits"], report["cache_misses"]), (67, 32))
        result = self.verify(report, records, case)
        self.assertFalse(result["accepted"])
        self.assertTrue(any("transitions" in message for message in result["errors"]))

    def test_wrong_target_settings(self):
        case = "multi-warm"
        report, records = evidence(case)
        report["manifest"]["library_targets"][1]["optimization"] = "0"
        self.assertFalse(self.verify(report, records, case)["accepted"])

    def test_wrong_archive_names(self):
        case = "multi-warm"
        report, records = evidence(case)
        report["built_libraries"]["Other"] = report["built_libraries"].pop("Math")
        self.assertFalse(self.verify(report, records, case)["accepted"])

    def test_wrong_resource_inventory(self):
        case = "multi-warm"
        report, records = evidence(case)
        report["resource_bytes"] = 13
        self.assertFalse(self.verify(report, records, case)["accepted"])

    def test_torn_journal(self):
        case = "multi-warm"
        report, records = evidence(case)
        (self.root / "report.json").write_text(json.dumps(report))
        (self.root / "stages.ndjson").write_text("".join(json.dumps(r) + "\n" for r in records[:-1]) + "{")
        _, result = verifier.read_run(self.root, case)
        self.assertFalse(result["accepted"])

    def test_wrong_case(self):
        self.assertFalse(self.verify(*evidence("multi-warm"), "multi-math-change")["accepted"])


if __name__ == "__main__":
    unittest.main()

class PerfReportTests(unittest.TestCase):
    def test_bad_sample_count_rejected(self):
        report,_=evidence("multi-warm")
        report.update(stage_samples=1,progress_notifications=1,stage_telemetry_seconds=0.1)
        result=verifier.inspect(report,None,"multi-warm")
        self.assertIn("stage sample count differs",result["errors"])
    def test_incomplete_shadow_counts_rejected(self):
        report,_=evidence("multi-warm")
        report["preprocess_audit"]=dict(mode="shadow_only_no_skips",new=1,fingerprint_changed=0,
            same_fingerprint_same_output=0,same_fingerprint_different_output=0,unavailable=0)
        result=verifier.inspect(report,None,"multi-warm")
        self.assertIn("inconsistent preprocess shadow audit counters",result["errors"])
    def test_full_shadow_counts_accepted_by_audit_check(self):
        report,_=evidence("multi-warm")
        report["preprocess_audit"]=dict(mode="shadow_only_no_skips",new=99,fingerprint_changed=0,
            same_fingerprint_same_output=0,same_fingerprint_different_output=0,unavailable=0)
        result=verifier.inspect(report,None,"multi-warm")
        self.assertNotIn("inconsistent preprocess shadow audit counters",result["errors"])

class ClosedReportTests(unittest.TestCase):
    def evidence_closed(self):
        report,_=evidence("multi-warm")
        report.update(dependency_units_captured=10,dependency_units_unavailable=0,dependency_units_reused=89)
        report["closed_preprocess"]=dict(enabled=True,eligible=89,hits=89,misses=0,bypassed=10,writes=0,store_failures=0,
            trace_rejected=0,driver_fallbacks=0,input_changes=0,sample_checks=2,sample_mismatches=0,cold_reference_checks=0,reference_mismatches=0)
        return report
    def test_closed_coverage(self):
        report=self.evidence_closed()
        result=verifier.inspect(report,None,"multi-warm")
        self.assertNotIn("closed preprocessing coverage mismatch",result["errors"])
        self.assertNotIn("dependency capture/reuse coverage mismatch",result["errors"])
    def test_bad_closed_hit_count(self):
        report=self.evidence_closed();report["closed_preprocess"]["hits"]=88
        result=verifier.inspect(report,None,"multi-warm")
        self.assertIn("closed preprocessing eligibility mismatch",result["errors"])
        self.assertIn("closed preprocessing reused trace count mismatch",result["errors"])
    def test_disabled_closed_has_activity(self):
        report=self.evidence_closed();report["closed_preprocess"]["enabled"]=False
        result=verifier.inspect(report,None,"multi-warm")
        self.assertIn("disabled closed preprocessing has activity",result["errors"])
