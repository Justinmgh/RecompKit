import ctypes
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
VISITOR=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p)

class DepfileParser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        root=pathlib.Path(cls.tmp.name)
        src=root/"parser.c";lib=root/"parser.so"
        src.write_text('#include "rk_depfile.h"\nint parse(const char *s,size_t n,RKDepfileVisitor v,void *ctx){return RKParseDepfile(s,n,v,ctx);}\n')
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),str(src),"-o",str(lib)],check=True)
        cls.parse=ctypes.CDLL(str(lib)).parse
        cls.parse.argtypes=[ctypes.c_char_p,ctypes.c_size_t,VISITOR,ctypes.c_void_p]
        cls.parse.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def run_parser(self,data):
        values=[]
        @VISITOR
        def visitor(p,n,ctx):
            values.append(ctypes.string_at(p,n))
            return 0
        return self.parse(data,len(data),visitor,None),values
    def test_normal(self):
        self.assertEqual(self.run_parser(b"rk-input: /p/a.cpp /sdk/header.h\n"),(2,[b"/p/a.cpp",b"/sdk/header.h"]))
    def test_escaped(self):
        self.assertEqual(self.run_parser(b"rk-input: a\\ b.h \\\n c\\#d.h dollar$$.h a\\\\b.h\n"),(4,[b"a b.h",b"c#d.h",b"dollar$.h",b"a\\b.h"]))
    def test_crlf(self):
        self.assertEqual(self.run_parser(b"rk-input: a.h \\\r\n b.h\r\n"),(2,[b"a.h",b"b.h"]))
    def test_invalid(self):
        for d in [b"bad: a.h",b"rk-input:",b"rk-input: a\x00b",b"rk-input: a\nsecond: b",b"rk-input: $x",b"rk-input: a\\",b"rk-input: "+b"a"*4097,b"rk-input: "+b"x "*8193,b"rk-input: "+b"a"*1048576]:
            with self.subTest(data=d[:50]): self.assertLess(self.run_parser(d)[0],0)
