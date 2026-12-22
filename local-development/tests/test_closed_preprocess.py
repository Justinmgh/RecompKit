import ctypes, pathlib, tempfile, subprocess, unittest, importlib.util
ROOT=pathlib.Path(__file__).resolve().parents[1]
VISIT=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p)
class ClosedScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.temp.name)
        (path/"scan.c").write_text('#include "rk_closed_scan.h"\nint scan(const char *p,size_t n,RKClosedInclude cb,void *ctx){return RKClosedScan(p,n,cb,ctx);}')
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),str(path/"scan.c"),"-o",str(path/"scan.so")],check=True)
        cls.scan=ctypes.CDLL(str(path/"scan.so")).scan
        cls.scan.argtypes=[ctypes.c_char_p,ctypes.c_size_t,VISIT,ctypes.c_void_p];cls.scan.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def parsed(self,content):
        names=[]
        @VISIT
        def visit(p,n,ctx):
            names.append(ctypes.string_at(p,n).decode("ascii"));return 0
        return bool(self.scan(content,len(content),visit,None)),names
    def test_allowed(self):
        for src,paths in [(b'int f(){return 42;}',[]),
                          (b'#include "factor.h"\n#pragma once\n#define K 7\n#ifndef F\n#error Missing\n#endif\n',["factor.h"]),
                          (b' # include "x.h"\r\n',["x.h"])]:
            with self.subTest(src=src):self.assertEqual(self.parsed(src),(True,paths))
    def test_dangerous_or_unproven(self):
        for src in [b'#include <vector>',b'#include HEADER',b'#include "../x.h"',b'#include "folder/x.h"',b'#include "/x.h"',
                    b'#include_next "x.h"',b'#import "x.h"',b'#include "."',b'#include ".."',b'#include "x.h" // comment',
                    b'#if __has_include("x.h")',b'#define A B',b'#define FN(x) x',b'#define P a##b',b'#pragma clang module import X',
                    b'int a=__LINE__;',b'const char *d=__TIME__;',b'_Pragma("once")',b'%:include "x.h"',b'??=include "x.h"',
                    b'\\\n#include "x.h"',b'/*c*/ #include "x.h"',b'#include "a.h"\x00',b'\xef\xbb\xbf#include "x.h"',
                    b'#define X 3\rgarbage',b'#if X > 0',b'#line 3',b'#undef X',b'#pragma once x',b'#else x',b'#define X 3u']:
            with self.subTest(src=src):self.assertFalse(self.parsed(src)[0])
    def test_scale_fixture_lexical_coverage(self):
        s=importlib.util.spec_from_file_location('fixture',ROOT/'scripts'/'prepare-scale-fixture.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)/'fixture';m.prepare(root)
            manifest=__import__('json').loads((root/'recompkit.json').read_text())
            sources=manifest['sources']+[x for group in manifest['library_targets'] for x in group['sources']]
            eligible=[p for p in sources if self.parsed((root/p).read_bytes())[0]]
            self.assertEqual(len(sources),387)
            self.assertEqual(len(eligible),378)
            self.assertNotIn('app/main.mm',eligible)
    def test_size_bound(self):
        self.assertFalse(self.parsed(b'x'*(1024*1024+1))[0])
    def test_no_cache_bypass_without_verified_trace(self):
        s=(ROOT/'src/rk_project_build.h').read_text()
        self.assertIn('if(RKClosedTraceMatches(closedSignature,trace))',s)
        self.assertIn('freshHash&&[freshHash isEqual:RKFileSHA256(pre)]',s)
        self.assertIn('closedSession restoreKey:closedSignature[@"key"] to:pre',s)
        self.assertIn('else if(!RKClosedTraceMatches(closedSignature,auditPaths))',s)
