import ctypes
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
GIB = 1024**3

class WorkerPolicy(unittest.TestCase):
    def test_bounds_and_pressure(self):
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d)/"policy.c"
            out = pathlib.Path(d)/"policy.so"
            src.write_text('#include "rk_worker_policy.h"\nunsigned policy(uint64_t a,uint64_t p,unsigned n,int c){return RKAdvisoryWorkerLimit(a,p,n,c);}\n')
            subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),str(src),"-o",str(out)],check=True)
            policy=ctypes.CDLL(str(out)).policy
            policy.argtypes=[ctypes.c_uint64,ctypes.c_uint64,ctypes.c_uint,ctypes.c_int]
            policy.restype=ctypes.c_uint
            for values, expected in [
                ((0,12*GIB,9,0),1), ((12*GIB,0,9,0),1),
                ((12*GIB,12*GIB,9,1),1), ((12*GIB,12*GIB,0,0),1),
                ((GIB,12*GIB,9,0),1), ((GIB+GIB//4,12*GIB,9,0),1),
                ((2*GIB,12*GIB,9,0),2), ((12*GIB,12*GIB,9,0),4),
                ((12*GIB,2*GIB,9,0),2), ((12*GIB,12*GIB,2,0),2),
                ((2**64-1,2**64-1,9,0),4)
            ]:
                with self.subTest(values=values): self.assertEqual(policy(*values),expected)
