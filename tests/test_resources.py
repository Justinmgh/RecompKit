import os,sys,pathlib,zipfile,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
def _case_sensitive():
    with tempfile.TemporaryDirectory() as d:
        pathlib.Path(d,'a').touch()
        return not pathlib.Path(d,'A').exists()
# macOS (APFS) volumes are usually case-insensitive: case-only name pairs cannot be created there.
CASE_SENSITIVE=_case_sensitive()
needs_case=unittest.skipUnless(CASE_SENSITIVE,'case-only name pairs need a case-sensitive filesystem')
class ResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.exe=pathlib.Path(cls.tmp.name)/'drv'
        subprocess.run(['cc','-std=c11','-fsanitize=address,undefined','-Wall','-Wextra','-Werror',*(['-fno-pie','-no-pie'] if sys.platform.startswith('linux') else []),'-I'+str(ROOT/'src'),str(ROOT/'src/rk_resources.c'),str(ROOT/'src/rk_zip.c'),str(ROOT/'tests/resources_driver.c'),'-o',str(cls.exe)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.r=pathlib.Path(self.t.name)
        (self.r/'Assets/sub').mkdir(parents=True);(self.r/'Assets/b.png').write_bytes(b'12345');(self.r/'Assets/sub/a.txt').write_bytes(b'xy');(self.r/'Assets/.DS_Store').write_bytes(b'z')
        (self.r/'x.json').write_bytes(b'{}')
    def tearDown(self):self.t.cleanup()
    def run_(self,*rel,reserved='Info.plist,App'):
        return subprocess.run([str(self.exe),str(self.r),reserved,*rel],capture_output=True,text=True,env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",UBSAN_OPTIONS="halt_on_error=1"))
    def test_sorted_deterministic_and_skips_ds_store(self):
        a=self.run_('x.json','Assets');b=self.run_('Assets','x.json')
        self.assertEqual(a.returncode,0,a.stderr);self.assertEqual(a.stdout,b.stdout)
        self.assertEqual(a.stdout.split(),['Assets/b.png','Assets/sub/a.txt','x.json','bytes','9'])
    def test_rejections(self):
        (self.r/'Info.plist').write_text('x');(self.r/'app').write_text('x')
        os.symlink(self.r/'x.json',self.r/'link.json');os.symlink(self.r/'Assets',self.r/'LinkedDir')
        (self.r/'Assets/inner').symlink_to(self.r/'x.json')
        if CASE_SENSITIVE:(self.r/'Case').mkdir();(self.r/'Case/F').write_text('1');(self.r/'Case/f').write_text('2')
        # 'app' vs reserved 'App' stays valid on both: the collision is checked case-insensitively.
        for c in ('../x.json','/etc/passwd','a//b','./x.json','missing','link.json','LinkedDir/b.png','Info.plist','app','Assets')+(('Case',) if CASE_SENSITIVE else ()):
            with self.subTest(strict=c):self.assertEqual(self.run_(c).returncode,3)
        self.assertEqual(self.run_('x.json','x.json').returncode,3)
    def test_empty_and_unsafe_names(self):
        self.assertEqual(self.run_().stdout,'bytes 0\n')
        p=self.r/'Names';p.mkdir()
        for name in ('A','B'):(p/name).touch()
        for name in ('A:bad','ü.txt'):
            q=p/name;q.touch()
            self.assertEqual(self.run_('Names').returncode,3);q.unlink()
    @needs_case
    def test_case_only_collisions(self):
        p=self.r/'Names';p.mkdir()
        for name in ('A','B','a'):(p/name).touch()
        self.assertEqual(self.run_('Names').returncode,3)
        (self.r/'Dir').mkdir();(self.r/'dir').mkdir()
        (self.r/'Dir/x').touch();(self.r/'dir/y').touch()
        self.assertEqual(self.run_('Dir','dir').returncode,3)
        (self.r/'file').touch();(self.r/'File').mkdir();(self.r/'File/child').touch()
        self.assertEqual(self.run_('file','File').returncode,3)
    def test_synthetic_collision_pairs_on_every_filesystem(self):
        exe=pathlib.Path(self.t.name)/'name-check'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',
                        str(ROOT/'tests/resource_names_driver.c'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    def test_resource_zip_roundtrip(self):
        env=dict(os.environ,ASAN_OPTIONS="detect_leaks=0:halt_on_error=1",UBSAN_OPTIONS="halt_on_error=1",RK_TEST_ZIP=str(self.r/'out.ipa'))
        result=subprocess.run([str(self.exe),str(self.r),'Info.plist,App','Assets','x.json'],capture_output=True,env=env)
        self.assertEqual(result.returncode,0,result.stderr)
        with zipfile.ZipFile(self.r/'out.ipa') as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.namelist(),['Assets/b.png','Assets/sub/a.txt','x.json'])
            self.assertEqual(archive.read('Assets/sub/a.txt'),b'xy')
            self.assertEqual(archive.read('x.json'),b'{}')
    def test_file_count_limit(self):
        d=self.r/'many';d.mkdir()
        for i in range(4097):(d/f'{i}').touch()
        self.assertEqual(self.run_('many').returncode,3)
        (d/'0').unlink();self.assertEqual(self.run_('many').returncode,0)
    def test_depth_and_size_limits(self):
        p=self.r/'deep'
        for _ in range(20):p/='d'
        p.mkdir(parents=True);(p/'f').touch()
        self.assertEqual(self.run_('deep').returncode,3)
        big=self.r/'big';big.mkdir()
        with open(big/'a','wb') as f:f.truncate(200*1024*1024)
        with open(big/'b','wb') as f:f.truncate(100*1024*1024)
        self.assertEqual(self.run_('big').returncode,3)
if __name__=='__main__':unittest.main()
