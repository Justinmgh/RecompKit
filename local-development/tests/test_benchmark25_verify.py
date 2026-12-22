import copy, importlib.util, pathlib, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location("bench",ROOT/"scripts/verify-benchmark25.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class BenchmarkVerify(unittest.TestCase):
    def setUp(self):
        scope="1"*64;digest="2"*64
        rows=[dict(mode=mode,warmup=i<2,valid=1,run_id=str(i),seconds=3 if mode=="on" else 2,scope=scope,ipa_sha256=digest) for i,mode in enumerate(m.MODES)]
        self.report=dict(comparison_scope=scope,ipa_sha256=digest,run_id="7",seconds=3,benchmark_suite=dict(state="complete",reason="",rows=rows,off_count=3,on_count=3,off_median=2,on_median=3,advice="prefer off"))
    def test_complete(self):
        self.assertEqual(m.summary(self.report)["advice"],"prefer off")
    def test_corruption(self):
        for key,val in [("mode","off"),("warmup",1),("valid",0),("scope","0"*64),("ipa_sha256","0"*64),("run_id","0"),("seconds",0)]:
            r=copy.deepcopy(self.report);r["benchmark_suite"]["rows"][3][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):m.summary(r)
    def test_median(self):
        self.report["benchmark_suite"]["on_median"]=1
        with self.assertRaises(ValueError):m.summary(self.report)
