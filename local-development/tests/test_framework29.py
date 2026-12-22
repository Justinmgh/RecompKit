import importlib.util, pathlib, tempfile, unittest, zipfile, plistlib, hashlib
root=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('framework29',root/'scripts/verify-framework29.py')
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class VerifyFramework29(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.p=pathlib.Path(self.temp.name)/'framework.zip'
        with zipfile.ZipFile(self.p,'w') as z:
            z.writestr('Bridge.framework/Bridge',b'fixture only')
            z.writestr('Bridge.framework/Info.plist',plistlib.dumps({'CFBundlePackageType':'FMWK','CFBundleExecutable':'Bridge'}))
        self.r=dict(status='passed_project_build',product_type='framework',manifest={'name':'Bridge'},
            framework={'install_name':'@rpath/Bridge.framework/Bridge','signed':True,'minos':16*65536},
            output_bytes=self.p.stat().st_size, framework_sha256=hashlib.sha256(self.p.read_bytes()).hexdigest(),
            steps=[{'name':k,'exit_code':0} for k in ('Link project ARM64 framework','Validate project framework','Package project framework ZIP')])
    def test_hash_and_structure(self):
        self.assertTrue(m.verify(self.r,self.p)['artifact_checked'])
    def test_bad_hash(self):
        self.r['framework_sha256']='a'*64
        with self.assertRaisesRegex(ValueError,'hash mismatch'):m.verify(self.r,self.p)
    def test_bad_stage(self):
        self.r['steps'][-1]['exit_code']=1
        with self.assertRaisesRegex(ValueError,'stages'):m.verify(self.r)
    def test_wrong_framework(self):
        self.r['framework']['install_name']='@rpath/Other.framework/Other'
        with self.assertRaisesRegex(ValueError,'install name'):m.verify(self.r)
