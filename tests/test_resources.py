import os,pathlib,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class ResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.exe=pathlib.Path(cls.tmp.name)/'drv'
        subprocess.run(['cc','-std=c11','-fsanitize=address,undefined','-Wall','-Wextra','-Werror','-I'+str(ROOT/'src'),str(ROOT/'src/rk_resources.c'),str(ROOT/'tests/resources_driver.c'),'-o',str(cls.exe)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.r=pathlib.Path(self.t.name)
        (self.r/'Assets/sub').mkdir(parents=True);(self.r/'Assets/b.png').write_bytes(b'12345');(self.r/'Assets/sub/a.txt').write_bytes(b'xy');(self.r/'Assets/.DS_Store').write_bytes(b'z')
        (self.r/'x.json').write_bytes(b'{}')
    def tearDown(self):self.t.cleanup()
    def run_(self,*rel,reserved='Info.plist,App'):
        return subprocess.run([str(self.exe),str(self.r),reserved,*rel],capture_output=True,text=True)
    def test_sorted_deterministic_and_skips_ds_store(self):
        a=self.run_('x.json','Assets');b=self.run_('Assets','x.json')
        self.assertEqual(a.returncode,0,a.stderr);self.assertEqual(a.stdout,b.stdout)
        self.assertEqual(a.stdout.split(),['Assets/b.png','Assets/sub/a.txt','x.json','bytes','9'])
    def test_rejections(self):
        (self.r/'Info.plist').write_text('x');(self.r/'app').write_text('x')
        os.symlink(self.r/'x.json',self.r/'link.json');os.symlink(self.r/'Assets',self.r/'LinkedDir')
        (self.r/'Assets/inner').symlink_to(self.r/'x.json')
        (self.r/'Case').mkdir();(self.r/'Case/F').write_text('1');(self.r/'Case/f').write_text('2')
        for c in ('../x.json','/etc/passwd','a//b','./x.json','missing','link.json','LinkedDir/b.png','Info.plist','app','Assets','Case'):
            with self.subTest(strict=c):self.assertEqual(self.run_(c).returncode,3)
        self.assertEqual(self.run_('x.json','x.json').returncode,3)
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
