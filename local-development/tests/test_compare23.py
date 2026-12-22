import ctypes,subprocess,pathlib,tempfile,unittest
root=pathlib.Path(__file__).resolve().parents[1]
class Compare(unittest.TestCase):
 def test_policy(self):
  with tempfile.TemporaryDirectory() as d:
   out=pathlib.Path(d)/'policy.so'
   subprocess.run(['cc','-shared','-fPIC','-Wall','-Werror','-I',str(root/'src'),'-x','c','-','-o',str(out)],input=b'#include "rk_compare.h"\nint check(double a,double b,unsigned n,unsigned m){return RKCacheVerdict(a,b,n,m);}',check=True)
   f=ctypes.CDLL(str(out)).check;f.argtypes=[ctypes.c_double]*2+[ctypes.c_uint]*2
   for a,b,n,m,v in [(2,1,2,3,0),(2,1,3,2,0),(2,1,3,3,1),(1,2,3,3,-1),(1,1.04,5,5,0),(1,.95,3,3,0),(0,1,3,3,0),(float('nan'),1,3,3,0)]:
    self.assertEqual(f(a,b,n,m),v)
