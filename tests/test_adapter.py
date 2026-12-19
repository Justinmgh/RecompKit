import pathlib,sys,unittest,subprocess,tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from adapt_upstream import adapt
SAMPLE='''SDK=$IPAB_HOME/sdks/iPhoneOS26.5.sdk
cmake -DCMAKE_BUILD_TYPE=Release \\
  -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ -DLLVM_USE_LINKER=lld
set(CMAKE_SYSTEM_NAME Darwin)
set(CMAKE_EXE_LINKER_FLAGS_INIT "-fuse-ld=lld")
set(CMAKE_SHARED_LINKER_FLAGS_INIT "-fuse-ld=lld")
set(CMAKE_MODULE_LINKER_FLAGS_INIT "-fuse-ld=lld")
cmake -DCMAKE_BUILD_TYPE=MinSizeRel \\
  -DLLVM_HOST_TRIPLE=arm64-apple-ios16.0 -DLLVM_BUILD_TOOLS=OFF
$NICE ninja -C "$OUT" -j"$J"
'''
class AdapterTests(unittest.TestCase):
    def test_linux_changes_only_sdk(self):
        self.assertEqual(adapt(SAMPLE,'linux'),SAMPLE.replace('SDK=$IPAB_HOME/sdks/iPhoneOS26.5.sdk','SDK=${RK_SDK:?Set RK_SDK}'))
    def test_macos(self):
        s=adapt(SAMPLE,'macos')
        self.assertIn('set(CMAKE_SYSTEM_NAME Darwin)',s)
        self.assertIn('-DLLVM_HOST_TRIPLE=arm64-apple-ios16.0 -DHAVE_LIBRT=OFF',s)
        self.assertNotIn('CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY',s)
        self.assertIn('set(CMAKE_MACOSX_BUNDLE OFF)',s)
        self.assertIn('-DCLANG_BUILD_TOOLS=OFF',s)
        self.assertEqual(s.count('-DCLANG_BUILD_TOOLS=OFF'),1)
        self.assertNotIn('-fuse-ld=lld',s)
        self.assertNotIn('LLVM_USE_LINKER',s)
        self.assertEqual(s.count('-DCMAKE_CXX_COMPILER_LAUNCHER'),2)
    def test_ninja_preflight(self):
        script=adapt(SAMPLE,'macos')
        guard=script[script.index('if grep'):script.index('$NICE ninja')]
        with tempfile.TemporaryDirectory() as out:
            for flags,expected in [('LINK_FLAGS = -Wl,-dead_strip',0),
                                   ('LINK_FLAGS = -Wl,--gc-sections',1),
                                   ('LINK_FLAGS = -Wl,-z,defs',1),
                                   ('LINK_LIBRARIES = libLLVM.a -lrt',1)]:
                with self.subTest(flags=flags):
                    pathlib.Path(out,'build.ninja').write_text('  '+flags+'\n')
                    result=subprocess.run(['bash','-c','OUT="$1"\n'+guard,'bash',out],capture_output=True)
                    self.assertEqual(result.returncode,expected,result.stderr)
    def test_reject_drift(self):
        with self.assertRaises(ValueError):adapt(SAMPLE.replace('set(CMAKE_SYSTEM_NAME Darwin)','set(CMAKE_SYSTEM_NAME Linux)'),'macos')
if __name__=='__main__':unittest.main()
