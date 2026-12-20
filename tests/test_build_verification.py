import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/verify-build.py"
spec = importlib.util.spec_from_file_location("verify_build", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class BuildVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.n = 0

    def tearDown(self):
        self.temp.cleanup()

    def fixture(self, case="scale-warm", seconds=3, build="9", legacy=False):
        self.n += 1
        folder = self.root / str(self.n)
        folder.mkdir()
        artifact = folder / "test.ipa"
        artifact.write_bytes(b"synthetic IPA bytes")
        data = dict(schema=1, app_build=build, seconds=seconds, started=str(self.n),
                    sdk="18.2", compiler="22.1.8", os="iPadOS 27.4", physical_memory_bytes=12*1024**3,
                    active_processors=9, thermal_start=0, thermal_end=0,
                    ipa_sha256=hashlib.sha256(artifact.read_bytes()).hexdigest(),
                    output_bytes=artifact.stat().st_size, macho=dict(platform=2, signature_command_present=1))
        if case == "suite":
            names = mod.SUITE_STAGES
            data.update(status="passed_build_suite", reused_objects=3,
                        cache_policy_test=dict(index_matches_disk=True, index_directory_scans=1))
        else:
            name, total, completed, hits, misses, sizes, _ = mod.CASES[case]
            group = 128 if total == 260 else 255
            targets = [dict(name=f"Group{i}", sources=[f"part-{i}-{j}.c" for j in range(group)])
                       for i in range((total-4)//group)]
            sources = [f"source-{i}.c" for i in range(4)]
            manifest = dict(name=name, sources=sources, library_targets=targets)
            if case.startswith("target-"):
                targets = [dict(name=side.capitalize(),sources=[f"{side}/part_{i}.c" for i in range(2)])
                           for side in ("left","right")]
                manifest.update(schema=2,library_targets=targets)
            names = ["Project and compiler preflight"]
            for source in (sources + [v for t in targets for v in t["sources"]])[:completed]:
                names.extend(["Preprocess: " + source, "Object: " + source])
            if case != "stress-checkpoint":
                names += ["Create static library: " + t["name"] for t in targets]
                names += ["Link project ARM64 executable", "Validate project executable", "Package project IPA"]
            data.update(status="passed_project_build", manifest=manifest, translation_units=total,
                        completed_translation_units=completed, cache_hits=hits, cache_misses=misses,
                        cache_writes=misses, cache_store_failures=0,
                        cache_index=dict(available=True, matches_disk=True, directory_scans=1),
                        built_libraries={t["name"]:dict(objects=n) for t,n in zip(targets,sizes)})
            if case == "stress-checkpoint":
                data.update(status="stopped", stop_reason="checkpoint_test", checkpoint_limit=12)
        data["steps"] = [dict(name=n,status="passed",exit_code=0,seconds=.001) for n in names]
        data["journal_records"] = 2*len(names)
        self.write(folder, data)
        if not legacy:
            self.write_journal(folder, data)
        return folder, data, artifact

    def write(self, folder, data):
        (folder/"report.json").write_text(json.dumps(data))

    def write_journal(self, folder, data):
        # Terminal comparison uses final counters, with a matching sequence.
        counters = {k:data[k] for k in mod.COUNTERS if k in data}
        target = data.get("manifest",{}).get("schema")==2
        if target:
            counters={k:0 for k in counters}
        with (folder/"stages.ndjson").open("w") as file:
            for i, step in enumerate(data["steps"]):
                for event, body in (("start", dict(name=step["name"],status="running")), ("finish",step)):
                    if target and event=="finish" and step["name"].startswith("Object: "):
                        miss=data["cache_misses"]==8 or (data["cache_misses"]==2 and "Object: left/" in step["name"])
                        counters["cache_misses" if miss else "cache_hits"]+=1
                        counters["completed_translation_units"]+=1
                        counters["cache_writes"]+=int(miss)
                    file.write(json.dumps(dict(event=event,step_index=i,step=body,counters=counters))+"\n")

    def test_all_presets(self):
        for case in ("suite", *mod.CASES):
            with self.subTest(case=case):
                folder, _, artifact = self.fixture(case)
                _, result = mod.read_run(folder,case,artifact=None if case=="stress-checkpoint" else artifact)
                self.assertTrue(result["accepted"], result["errors"])
                self.assertFalse(result["signed_launch_verified"])
                self.assertEqual(result["artifact_checked"],case!="stress-checkpoint")

    def test_target_change_rejects_correct_total_wrong_objects(self):
        folder,data,_=self.fixture("target-left-change")
        path=folder/"stages.ndjson"
        records=[json.loads(line) for line in path.read_text().splitlines()]
        counters={k:0 for k in mod.COUNTERS}
        for row in records:
            if row["event"]=="finish" and row["step"]["name"].startswith("Object: "):
                miss=row["step"]["name"].startswith("Object: right/")
                counters["cache_misses" if miss else "cache_hits"]+=1
                counters["cache_writes"]+=int(miss)
                counters["completed_translation_units"]+=1
            row["counters"]=dict(counters)
        path.write_text("".join(json.dumps(row)+"\n" for row in records))
        result=mod.read_run(folder,"target-left-change")[1]
        self.assertIn("object cache hit/miss transitions do not match target expectation",result["errors"])

    def test_artifact_mutated(self):
        folder, _, artifact = self.fixture()
        artifact.write_bytes(b"different bytes")
        self.assertFalse(mod.read_run(folder,"scale-warm",artifact=artifact)[1]["accepted"])

    def test_wrong_counter_and_cache_index(self):
        folder,data,_ = self.fixture()
        data["cache_hits"] = 259
        data["cache_index"]["matches_disk"] = False
        self.write(folder,data)
        result = mod.read_run(folder,"scale-warm")[1]
        self.assertFalse(result["accepted"])
        self.assertIn("journal counter differs: cache_hits",result["errors"])

    def test_device_cache_match_numeric_boolean(self):
        folder,data,_ = self.fixture()
        for value, expected in [(1, True), (True, True), (0, False),
                                (False, False), (2, False), (1.0, False),
                                ("1", False), (None, False)]:
            with self.subTest(value=value):
                data["cache_index"]["matches_disk"] = value
                self.write(folder,data)
                self.assertEqual(mod.read_run(folder,"scale-warm")[1]["accepted"], expected)

    def test_wrong_stage_with_same_count(self):
        folder,data,_ = self.fixture()
        data["steps"][10]["name"] = "Preprocess: other.c"
        self.write(folder,data)
        self.write_journal(folder,data)
        self.assertIn("wrong project stage sequence",mod.read_run(folder,"scale-warm")[1]["errors"])

    def test_terminal_torn_tail_rejected(self):
        folder,_,_ = self.fixture()
        with (folder/"stages.ndjson").open("ab") as file:file.write(b'{"event":')
        result = mod.read_run(folder,"scale-warm")[1]
        self.assertIn("terminal report has torn journal tail",result["errors"])

    def test_interrupted_snapshot_lags_journal(self):
        folder,data,_ = self.fixture()
        data["status"] = "running"
        data["steps"] = data["steps"][:10]
        self.write(folder,data)
        self.assertTrue(mod.read_run(folder,"interrupted")[1]["accepted"])
        self.assertFalse(mod.read_run(folder,"scale-warm")[1]["accepted"])

    def test_interrupted_open_step_matches_finished_step(self):
        folder,data,_ = self.fixture()
        data["status"] = "running"
        data["steps"] = data["steps"][:10]
        data["steps"][-1] = dict(name=data["steps"][-1]["name"],status="running")
        self.write(folder,data)
        self.assertTrue(mod.read_run(folder,"interrupted")[1]["accepted"])
        data["steps"][-1]["name"] = "different"
        self.write(folder,data)
        self.assertFalse(mod.read_run(folder,"interrupted")[1]["accepted"])

    def test_legacy_requires_opt_in(self):
        folder,_,_ = self.fixture(legacy=True,build="8")
        with self.assertRaises(FileNotFoundError):mod.read_run(folder,"scale-warm")
        result = mod.read_run(folder,"scale-warm",legacy=True)[1]
        self.assertTrue(result["accepted"])
        self.assertFalse(result["journal_checked"])
        modern,_,_ = self.fixture(legacy=True)
        with self.assertRaises(FileNotFoundError):mod.read_run(modern,"scale-warm",legacy=True)

    def test_median_and_range(self):
        baseline = [self.fixture(seconds=t,build="8",legacy=True)[0] for t in (4,8,6)]
        candidate = [self.fixture(seconds=t)[0] for t in (3,5,4)]
        result = mod.compare(baseline,candidate,"scale-warm",legacy=True)
        stats = result["metrics"]["seconds"]
        self.assertEqual(stats["baseline_median"],6)
        self.assertEqual(stats["candidate_median"],4)
        self.assertEqual(stats["baseline_range"],[4,8])
        self.assertAlmostEqual(stats["change_percent"],-100/3)

    def test_comparison_rejects_duplicate_and_environment_drift(self):
        baseline,_,_ = self.fixture()
        with self.assertRaisesRegex(ValueError,"duplicate"):mod.compare([baseline],[baseline],"scale-warm")
        candidate,data,_ = self.fixture()
        data["sdk"] = "different"
        self.write(candidate,data)
        with self.assertRaisesRegex(ValueError,"environment"):mod.compare([baseline],[candidate],"scale-warm")

    def test_comparison_rejects_thermal_change(self):
        a,_,_ = self.fixture()
        b,data,_ = self.fixture()
        data["thermal_end"] = 2
        self.write(b,data)
        with self.assertRaisesRegex(ValueError,"nominal"):mod.compare([a],[b],"scale-warm")

    def test_malformed_report_clean_cli_exit(self):
        folder,_,_ = self.fixture()
        (folder/"report.json").write_text('{"schema":NaN}')
        result = self.cli(folder)
        self.assertEqual(result.returncode,2)
        self.assertNotIn("Traceback",result.stderr)

    def test_oversized_report_rejected(self):
        folder,_,_ = self.fixture()
        with (folder/"report.json").open("wb") as file:file.truncate(mod.MAX_REPORT_BYTES+1)
        self.assertEqual(self.cli(folder).returncode,2)

    def test_cli_acceptance_failure_exit_code(self):
        folder,data,_ = self.fixture()
        data["seconds"] = -1
        self.write(folder,data)
        result = self.cli(folder)
        self.assertEqual(result.returncode,1)
        self.assertFalse(json.loads(result.stdout)["accepted"])

    def cli(self,folder):
        return subprocess.run([sys.executable,str(SCRIPT),"verify",str(folder),"--case","scale-warm"],
                              capture_output=True,text=True)


if __name__ == "__main__":
    unittest.main()
