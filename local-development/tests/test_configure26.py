import ctypes, pathlib, subprocess, tempfile, unittest, importlib.util
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location("gen",ROOT/"scripts/prepare-generated.py");gen=importlib.util.module_from_spec(s);s.loader.exec_module(gen)
class Var(ctypes.Structure):
    _fields_=[("name",ctypes.c_char_p),("value",ctypes.c_char_p)]
class Configure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();lib=pathlib.Path(cls.tmp.name)/"configure.so"
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),"-x","c","-","-o",str(lib)],input=b'#include "rk_configure.h"\nint render(const char *p,size_t l,const RKConfigureVar *v,size_t n,char *o,size_t c,size_t *s){return RKConfigureRender(p,l,v,n,o,c,s);}',check=True)
        cls.fn=ctypes.CDLL(str(lib)).render
        cls.fn.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(Var),ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def render(self,text,vars,cap=8192):
        data=text.encode();rows=(Var*len(vars))(*(Var(k.encode(),v.encode()) for k,v in vars.items()));out=ctypes.create_string_buffer(cap);size=ctypes.c_size_t()
        rc=self.fn(data,len(data),rows,len(vars),out,cap,ctypes.byref(size));return rc,out.raw[:size.value].decode()
    def test_equivalence(self):
        for text,vars in [
          ("#define X @FOO@\n",{"FOO":"7"}),
          ("#cmakedefine TEST @TEST@\n",{"TEST":"1"}),
          ("#cmakedefine TEST @UNSET@\n",{"TEST":"0"}),
          ("#cmakedefine EMPTY\n",{}),
          ("@A@ @B@\nlast",{"A":"α","B":"@A@"}),
          ("#define VERSION @A@\r\n",{"A":"1"}),
          ("// no replacement @123@\n",{}),
        ]:
            with self.subTest(text=text):
                rc,out=self.render(text,vars);self.assertEqual(rc,0)
                self.assertEqual(out,gen.configure(text.replace("\r\n","\n"),vars))
    def test_refused(self):
        for text,vars in [("@UNKNOWN@",{}),("#cmakedefine01 X\n",{"X":"1"}),("${X}",{"X":"1"}),("abc\0",{}),("@A@",{"a":"1"}),("@A@",{"A":"x"*4097})]:
            with self.subTest(text=text[:40]):self.assertNotEqual(self.render(text,vars)[0],0)
        self.assertNotEqual(self.render("@A@",{"A":"123456"},cap=2)[0],0)
