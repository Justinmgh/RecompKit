import pathlib, subprocess, tempfile, unittest, shutil
ROOT=pathlib.Path(__file__).resolve().parents[1]
class PerfPolicy(unittest.TestCase):
    def test_native_policy(self):
        cc=shutil.which("cc")
        if not cc:self.skipTest("C compiler not available")
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)
            (p/"check.c").write_text(r'''
#include <assert.h>
#include "rk_perf_policy.h"
int main(void){
    unsigned sampled=0;
    for(size_t i=1;i<=776;i++){
        sampled+=RKSampleStage(i,true,false);
        assert(RKSampleStage(i,true,true));
        assert(RKSampleStage(i,false,false));
    }
    assert(sampled==194);
    assert(RKNotifyStage(false,true,1,1));
    assert(RKNotifyStage(true,false,1,1));
    assert(!RKNotifyStage(true,true,1.05,1));
    assert(RKNotifyStage(true,true,1.2,1));
    assert(RKNotifyStage(true,true,0.5,1));
    assert(RKClassifyShadow(false,false,false)==RKShadowNew);
    assert(RKClassifyShadow(true,false,true)==RKShadowChanged);
    assert(RKClassifyShadow(true,false,false)==RKShadowChanged);
    assert(RKClassifyShadow(true,true,true)==RKShadowMatch);
    assert(RKClassifyShadow(true,true,false)==RKShadowMismatch);
    return 0;
}''')
            subprocess.run([cc,"-std=c11","-Wall","-Wextra","-Werror","-I",str(ROOT/"src"),str(p/"check.c"),"-o",str(p/"check")],check=True)
            subprocess.run([str(p/"check")],check=True)
    def test_negative_include_probe_not_captured_by_depfile(self):
        cc=shutil.which("clang") or shutil.which("cc")
        if not cc:self.skipTest("C compiler unavailable")
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)
            (p/"unit.c").write_text('#if __has_include("optional.h")\nint x=1;\n#else\nint x=0;\n#endif\n')
            def preprocess():
                subprocess.run([cc,"-E","-MD","-MF","unit.d","unit.c","-o","unit.pp"],cwd=p,check=True)
                return (p/"unit.d").read_bytes(),(p/"unit.pp").read_bytes()
            a=preprocess()
            (p/"optional.h").touch()
            b=preprocess()
            self.assertEqual(a[0],b[0])
            self.assertNotEqual(a[1],b[1])
    def test_audit_cannot_skip_preprocess(self):
        source=(ROOT/"src/rk_project_build.h").read_text()
        start=source.index('rc=stage([@"Preprocess: ')
        end=source.index('rc=stage([@"Object: ')
        part=source[start:end]
        self.assertIn("return invoke(preArgs,NO)",part)
        self.assertLess(part.index("RKFileSHA256(pre)"),part.index("RKObservePreprocess"))
        self.assertIn("preHash]",part)
        self.assertNotIn("RKShadow",part)
