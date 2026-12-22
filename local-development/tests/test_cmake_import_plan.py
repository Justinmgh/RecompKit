import importlib.util
import json
import pathlib
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("planner",pathlib.Path(__file__).resolve().parents[1]/"scripts/plan-cmake-import.py")
planner=importlib.util.module_from_spec(spec); spec.loader.exec_module(planner)
class ImportPlan(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        self.refs=[]
        self.target("App","EXECUTABLE",["Engine","Data"],"app.cpp")
        self.target("Engine","STATIC_LIBRARY",["Data"],"engine.cpp")
        self.target("Data","STATIC_LIBRARY",[],"data.cpp")
        self.model()
    def write(self,name,data):
        (self.root/name).write_text(json.dumps(data))
    def target(self,name,kind,deps,source):
        filename=name+".json"
        if not any(r["id"]==name for r in self.refs):
            self.refs.append({"name":name,"id":name,"jsonFile":filename})
        self.write(filename,{"id":name,"name":name,"type":kind,"dependencies":[{"id":d} for d in deps],
             "compileGroups":[{}],"sources":[{"path":source,"compileGroupIndex":0}]})
    def model(self):
        self.write("model.json",{"kind":"codemodel","version":{"major":2},"configurations":[{"name":"Release","targets":self.refs}]})
    def plan(self,config="Release"):
        return planner.plan(self.root/"model.json",config,"App")
    def test_dependency_order(self):
        p=self.plan()
        self.assertEqual(p["archive_order_candidate"],["Engine","Data"])
        self.assertEqual(p["candidate_target_deps"],["Engine=Data"])
        self.assertEqual(p["total_compiled_sources"],3)
        self.assertEqual(p["status"],"needs_compile_and_link_review")
    def test_unknown_config(self):
        with self.assertRaises(ValueError): self.plan("Debug")
    def test_cycle(self):
        self.target("Data","STATIC_LIBRARY",["Engine"],"data.cpp")
        with self.assertRaisesRegex(ValueError,"cyclic"): self.plan()
    def test_unsupported(self):
        self.target("Data","SHARED_LIBRARY",[],"data.cpp")
        self.assertEqual(self.plan()["status"],"blocked")
    def test_missing_dependency(self):
        self.target("Data","STATIC_LIBRARY",["Missing"],"data.cpp")
        with self.assertRaisesRegex(ValueError,"unresolved"): self.plan()
    def test_duplicate_source(self):
        self.target("Data","STATIC_LIBRARY",[],"app.cpp")
        self.assertEqual(self.plan()["status"],"blocked")
    def test_bad_path(self):
        self.refs[0]["jsonFile"]="../model.json";self.model()
        with self.assertRaises(ValueError): self.plan()
    def test_symlink(self):
        (self.root/"Data.json").unlink()
        (self.root/"Data.json").symlink_to(self.root/"Engine.json")
        with self.assertRaises(ValueError): self.plan()
    def test_native_archive_limit(self):
        target=json.loads((self.root/"Data.json").read_text())
        target["sources"]=[{"path":f"src/{i}.cpp","compileGroupIndex":0} for i in range(513)]
        self.write("Data.json",target)
        self.assertEqual(self.plan()["status"],"blocked")
    def test_compile_group_and_link_inventory(self):
        target=json.loads((self.root/"App.json").read_text())
        target["compileGroups"]=[{"language":"CXX","compileCommandFragments":[{"fragment":"-O2"}],"includes":[{"path":"inc"}],"defines":[{"define":"TEST=1"}]}]
        target["link"]={"commandFragments":[{"role":"libraries","fragment":"libEngine.a"}]}
        self.write("App.json",target)
        row=self.plan()["targets"][0]
        self.assertEqual(row["compile_groups"],[{"index":0,"language":"CXX","source_count":1,"compile_fragments":["-O2"],"include_count":1,"define_count":1}])
        self.assertEqual(row["link_fragments"],[{"role":"libraries","fragment":"libEngine.a"}])
    def test_unsupported_language(self):
        target=json.loads((self.root/"App.json").read_text())
        target["compileGroups"]=[{"language":"CUDA"}]
        self.write("App.json",target)
        self.assertEqual(self.plan()["status"],"blocked")
    def test_invalid_compile_fragment(self):
        target=json.loads((self.root/"App.json").read_text())
        target["compileGroups"]=[{"compileCommandFragments":[{"fragment":3}]}]
        self.write("App.json",target)
        with self.assertRaises(ValueError):self.plan()
    def test_invalid_link_fragment(self):
        target=json.loads((self.root/"App.json").read_text())
        target["link"]={"commandFragments":[{"fragment":"-lfoo"}]}
        self.write("App.json",target)
        with self.assertRaises(ValueError):self.plan()
