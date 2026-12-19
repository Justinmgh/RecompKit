import os,pathlib,subprocess,tempfile,unittest,zipfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
class ZipTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.d=pathlib.Path(self.temp.name)
        self.exe=self.d/'driver'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I'+str(ROOT/'src'),str(ROOT/'src/rk_zip.c'),str(ROOT/'tests/zip_driver.c'),'-o',str(self.exe)],check=True)
        self.a=self.d/'binary'; self.b=self.d/'plist'; self.o=self.d/'app.ipa'
        self.a.write_bytes(os.urandom(200000));self.b.write_bytes(b'<plist/>')
    def tearDown(self): self.temp.cleanup()
    def runzip(self,name='Payload/LocalTest.app/Info.plist'):
        return subprocess.run([self.exe,self.o,self.a,self.b,name]).returncode
    def test_roundtrip(self):
        self.assertEqual(self.runzip(),0)
        with zipfile.ZipFile(self.o) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('Payload/LocalTest.app/LocalTest'),self.a.read_bytes())
            self.assertEqual(z.read('Payload/LocalTest.app/Info.plist'),self.b.read_bytes())
            self.assertEqual((z.infolist()[0].external_attr>>16)&0o777,0o755)
    def test_traversal(self):
        for name in ('../bad','/abs','a/../b','a//b','a/','a\\b'):
            self.assertNotEqual(self.runzip(name),0)
            self.assertFalse(self.o.exists())
    def test_duplicate(self):
        self.assertNotEqual(self.runzip('Payload/LocalTest.app/LocalTest'),0)
    def test_missing_source(self):
        self.b.unlink();self.assertNotEqual(self.runzip(),0);self.assertFalse(self.o.exists())
if __name__=='__main__':unittest.main()
