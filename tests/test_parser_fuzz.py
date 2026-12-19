import pathlib,subprocess,tempfile,unittest
from test_archive import bsd,member,obj
from test_macho import binary
ROOT=pathlib.Path(__file__).resolve().parents[1]
ITERATIONS='4000'
class ParserFuzzTests(unittest.TestCase):
    """Mutated inputs must never trigger ASan/UBSan findings or crashes (host-only; not device validation)."""
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.dir=pathlib.Path(cls.tmp.name)
        cls.exe=cls.dir/'fuzz'
        subprocess.run(['cc','-std=c11','-g','-O1','-fsanitize=address,undefined','-fno-sanitize-recover=undefined',
                        '-I',str(ROOT/'src'),str(ROOT/'tests/fuzz_driver.c'),str(ROOT/'src/rk_archive.c'),
                        str(ROOT/'src/rk_macho.c'),'-o',str(cls.exe)],check=True)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def run_fuzz(self,kind,seed):
        path=self.dir/(kind+'.seed');path.write_bytes(seed)
        r=subprocess.run([str(self.exe),kind,str(path),ITERATIONS,str(self.dir/'case')],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
    def test_macho(self):self.run_fuzz('macho',binary())
    def test_archive(self):
        self.run_fuzz('archive',b'!<arch>\n'+member('/',b'\0'*8)+bsd('long-object-name.o',obj())+member('b.o/',obj()))
if __name__=='__main__':unittest.main()
