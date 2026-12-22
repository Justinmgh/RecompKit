import ctypes
import pathlib
import subprocess
import tempfile
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class StableIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.tmp.name)
        (path/"identity.c").write_text('#include "rk_selfhost_identity.h"\nint valid(const char *b,const char *n,const char *i){return RKSelfHostIdentity(b,n,i);}\n')
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),str(path/"identity.c"),"-o",str(path/"identity.so")],check=True)
        cls.valid=ctypes.CDLL(str(path/"identity.so")).valid
        cls.valid.argtypes=[ctypes.c_char_p]*3
        cls.valid.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def check(self,build,name,bundle,expected):
        self.assertEqual(self.valid(build.encode(),name.encode(),bundle.encode()),expected)
    def test_legacy(self):
        for i in [1,13,17]:self.check(str(i),f"RecompKit{i}",f"dev.recompkit.selfhost{i}",1)
    def test_stable(self):
        for i in [18,19,20,99,999999999]:self.check(str(i),"RecompKit18","dev.recompkit.selfhost18",1)
    def test_future_id_change_refused(self):
        self.check("19","RecompKit19","dev.recompkit.selfhost19",0)
    def test_mismatch_refused(self):
        self.check("17","RecompKit18","dev.recompkit.selfhost18",0)
        self.check("19","RecompKit18","dev.recompkit.selfhost19",0)
        self.check("19","RecompKit19","dev.recompkit.selfhost18",0)
    def test_malformed_builds(self):
        for b in ["","0","018","-1","18.0","9999999999","18 "]:self.check(b,"RecompKit18","dev.recompkit.selfhost18",0)
