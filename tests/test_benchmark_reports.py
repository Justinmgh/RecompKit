import importlib.util
import json
import pathlib
import tempfile
import unittest
import uuid

spec=importlib.util.spec_from_file_location("benchmark",pathlib.Path(__file__).resolve().parents[1]/"scripts/benchmark-reports.py")
benchmark=importlib.util.module_from_spec(spec);spec.loader.exec_module(benchmark)

class BenchmarkReports(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
    def report(self,seconds=1,**kwargs):
        ident=str(uuid.uuid4())
        d={"schema":1,"status":"passed_project_build","manifest":{"name":"Fixture"},"run_id":ident,
          "app_build":"13","sdk":"18.2","compiler":"22","os":"test",
          "seconds":seconds,"cache_hits":1,"cache_misses":0,"translation_units":1,"completed_translation_units":1,
          "steps":[{"status":"passed","exit_code":0,"seconds":seconds}],"phase_seconds":{"preprocess":seconds}}
        d.update(kwargs)
        p=self.root/(ident+".json");p.write_text(json.dumps(d));return p
    def test_medians(self):
        p=benchmark.compare([("cold",self.report(1)),("cold",self.report(3)),("warm",self.report(.2))])
        self.assertEqual(p["groups"]["cold"]["median"]["seconds"],2)
        self.assertEqual(p["groups"]["warm"]["runs"],1)
    def test_duplicate(self):
        p=self.report()
        with self.assertRaisesRegex(ValueError,"duplicate"):benchmark.compare([("a",p),("b",p)])
    def test_different_manifest(self):
        with self.assertRaisesRegex(ValueError,"differs"):benchmark.compare([("a",self.report()),("b",self.report(manifest={"name":"Other"}))])
    def test_bad_counts(self):
        with self.assertRaisesRegex(ValueError,"counters"):benchmark.compare([("a",self.report(cache_misses=4))])
    def test_bad_stage(self):
        with self.assertRaisesRegex(ValueError,"stage"):benchmark.compare([("a",self.report(steps=[{"status":"failed","seconds":1,"exit_code":1}]))])
