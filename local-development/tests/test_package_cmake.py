import importlib.util,json,pathlib,tempfile,unittest,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location("package",ROOT/"scripts/package-cmake-project.py")
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Package(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.parent=pathlib.Path(self.temp.name);self.root=self.parent/"src";self.root.mkdir()
        (self.root/"main.cpp").write_text("int main(){return 0;}")
        (self.root/"include").mkdir()
        self.candidate={"manifest":{"schema":2,"name":"App","bundle_id":"dev.test.app","version":"1","build":"1","sources":["main.cpp"],"include_dirs":["include"]}}
        self.output=self.parent/"App.zip"
    def test_review(self):
        with self.assertRaisesRegex(ValueError,"approval"):m.package(self.root,self.output,self.candidate)
        self.assertFalse(self.output.exists())
    def test_package(self):
        report=m.package(self.root,self.output,self.candidate,reviewed_link=True)
        self.assertEqual(report["sources"],1)
        self.assertFalse((self.root/"recompkit.json").exists())
        with zipfile.ZipFile(self.output) as z:
            self.assertEqual(set(z.namelist()),{"main.cpp","recompkit.json","portable.lock.json","include/"})
            self.assertEqual(json.loads(z.read("recompkit.json")),self.candidate["manifest"])
        with self.assertRaises(ValueError):m.package(self.root,self.output,self.candidate,reviewed_link=True)
    def test_preserve_existing_manifest(self):
        p=self.root/"recompkit.json";p.write_text("original")
        m.package(self.root,self.output,self.candidate,reviewed_link=True)
        self.assertEqual(p.read_text(),"original")
    def test_refuse_big_file(self):
        (self.root/"main.cpp").write_bytes(b"x"*(8*1024*1024+1))
        with self.assertRaisesRegex(ValueError,"limits"):m.package(self.root,self.output,self.candidate,reviewed_link=True)
        self.assertFalse(self.output.exists())
