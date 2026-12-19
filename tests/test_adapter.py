import pathlib,sys,unittest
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
  -DLLVM_BUILD_TOOLS=OFF
'''
class AdapterTests(unittest.TestCase):
    def test_linux_changes_only_sdk(self):
        self.assertEqual(adapt(SAMPLE,'linux'),SAMPLE.replace('SDK=$IPAB_HOME/sdks/iPhoneOS26.5.sdk','SDK=${RK_SDK:?Set RK_SDK}'))
    def test_macos(self):
        s=adapt(SAMPLE,'macos')
        self.assertIn('set(CMAKE_SYSTEM_NAME iOS)',s)
        self.assertIn('set(CMAKE_MACOSX_BUNDLE OFF)',s)
        self.assertIn('-DCLANG_BUILD_TOOLS=OFF',s)
        self.assertEqual(s.count('-DCLANG_BUILD_TOOLS=OFF'),1)
        self.assertNotIn('-fuse-ld=lld',s)
        self.assertNotIn('LLVM_USE_LINKER',s)
        self.assertEqual(s.count('-DCMAKE_CXX_COMPILER_LAUNCHER'),2)
    def test_reject_drift(self):
        with self.assertRaises(ValueError):adapt(SAMPLE.replace('set(CMAKE_SYSTEM_NAME Darwin)','set(CMAKE_SYSTEM_NAME Linux)'),'macos')
if __name__=='__main__':unittest.main()
