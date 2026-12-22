import ctypes, pathlib, tempfile, subprocess, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class WorkspaceGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        output=pathlib.Path(cls.temp.name)/'graph.so'
        subprocess.run(['cc','-shared','-fPIC','-Wall','-Wextra','-Werror','-I',str(ROOT/'src'),'-x','c','-','-o',str(output)],input=b'#include "rk_graph.h"\nint order(unsigned n,const uint32_t*d,uint32_t r,unsigned*o){return RKGraphOrder(n,d,r,o);}',check=True)
        cls.lib=ctypes.CDLL(str(output));cls.lib.order.argtypes=[ctypes.c_uint,ctypes.POINTER(ctypes.c_uint32),ctypes.c_uint32,ctypes.POINTER(ctypes.c_uint)]
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def check(self, masks, roots):
        n=len(masks);out=(ctypes.c_uint*n)()
        rc=self.lib.order(n,(ctypes.c_uint32*n)(*masks),roots,out)
        return rc,list(out)
    def test_reverse_declared_chain(self):self.assertEqual(self.check([4,0,2],1),(0,[1,2,0]))
    def test_diamond(self):self.assertEqual(self.check([6,8,8,0],1),(0,[3,1,2,0]))
    def test_cycle(self):self.assertEqual(self.check([2,1],1)[0],3)
    def test_self_loop(self):self.assertEqual(self.check([1],1)[0],1)
    def test_unknown_dependency(self):self.assertEqual(self.check([2],1)[0],1)
    def test_unknown_root(self):self.assertEqual(self.check([0],2)[0],1)
    def test_unreachable(self):self.assertEqual(self.check([0,0],1)[0],2)
    def test_multiple_roots(self):self.assertEqual(self.check([0,0],3),(0,[0,1]))
    def test_limit(self):self.assertEqual(self.check([0]*17,1)[0],1)
