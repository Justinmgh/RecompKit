import os,pathlib,re,subprocess,sys,tempfile,unittest
from test_archive import bsd,member,obj
from test_macho import binary
ROOT=pathlib.Path(__file__).resolve().parents[1]
ITERATIONS=4000
@unittest.skipUnless(sys.platform.startswith('linux'),'Linux sanitizer host test')
class ParserFuzzTests(unittest.TestCase):
    """Mutated inputs must never trigger ASan/UBSan findings or crashes (host-only; not device validation)."""
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.dir=pathlib.Path(cls.tmp.name)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.exe=cls.dir/'fuzz'
        subprocess.run(['cc','-std=c11','-g','-O1','-Wall','-Wextra','-Werror','-no-pie',
                        '-fsanitize=address,undefined','-fno-sanitize-recover=all',
                        '-I',str(ROOT/'src'),str(ROOT/'tests/fuzz_driver.c'),str(ROOT/'src/rk_archive.c'),
                        str(ROOT/'src/rk_macho.c'),'-o',str(cls.exe)],check=True,timeout=60)
    def invoke(self,kind,seed,iterations=ITERATIONS):
        path=self.dir/(kind+'.seed');path.write_bytes(seed)
        env=os.environ.copy()
        # LSan needs process inspection which may be denied on restricted hosts.
        # Keep ASan/UBSan fatal; this is not a leak-detection test.
        env['ASAN_OPTIONS']='detect_leaks=0:halt_on_error=1'
        env['UBSAN_OPTIONS']='halt_on_error=1:print_stacktrace=1'
        return subprocess.run([str(self.exe),kind,str(path),str(iterations),str(self.dir/'case')],
                              capture_output=True,text=True,env=env,timeout=60)
    def run_fuzz(self,kind,seed):
        r=self.invoke(kind,seed)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(r.stderr,'')
        match=re.fullmatch(r'(\d+)/(\d+) accepted\n',r.stdout)
        self.assertIsNotNone(match,r.stdout)
        accepted,total=map(int,match.groups())
        self.assertEqual(total,ITERATIONS)
        self.assertGreater(accepted,0)
        self.assertLess(accepted,total)
    def test_macho(self):self.run_fuzz('macho',binary())
    def test_archive(self):
        self.run_fuzz('archive',b'!<arch>\n'+member('/',b'\0'*8)+bsd('long-object-name.o',obj())+member('b.o/',obj()))
    def test_reject_invalid_seeds_and_arguments(self):
        for kind,seed,iterations in [('macho',b'',1),('macho',b'invalid',1),('archive',b'invalid',1),
                                    ('macho',b'x'*65537,1),('invalid',binary(),1),('macho',binary(),0)]:
            with self.subTest(kind=kind,seed_length=len(seed),iterations=iterations):
                r=self.invoke(kind,seed,iterations)
                self.assertEqual(r.returncode,2,r.stderr)
                self.assertEqual(r.stderr,'')
if __name__=='__main__':unittest.main()
