import ctypes, pathlib, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Benchmark(unittest.TestCase):
    def test_schedule(self):
        with tempfile.TemporaryDirectory() as d:
            lib=pathlib.Path(d)/"policy.so"
            subprocess.run(["cc","-Wall","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),"-x","c","-","-o",str(lib)],input=b'#include "rk_benchmark.h"\nint mode(unsigned n){return RKBenchmarkMode(n);}',check=True)
            fn=ctypes.CDLL(str(lib)).mode
            self.assertEqual([fn(i) for i in range(10)],[0,1,0,1,1,0,0,1,-1,-1])
