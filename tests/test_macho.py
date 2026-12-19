import ctypes,pathlib,subprocess,tempfile,struct,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Info(ctypes.Structure):
    _fields_=[(x,ctypes.c_uint) for x in ('platform','minos','sdk','has_signature')]
def binary(platform=2,cpu=0x100000c,ft=2,cmdsize=24,signature=True,offset=None):
    cmd=struct.pack('<6I',0x32,cmdsize,platform,0x100000,0x1a0400,0)
    if signature:
        cmd+=struct.pack('<4I',0x1d,16,offset if offset is not None else 32+len(cmd)+16,8)
    return struct.pack('<8I',0xfeedfacf,cpu,0,ft,1+signature,len(cmd),0,0)+cmd+(b'12345678' if signature else b'')
class MachOTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.tmp.name)
        lib=path/'test.so'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC',str(ROOT/'src/rk_macho.c'),'-o',str(lib)],check=True)
        cls.fn=ctypes.CDLL(str(lib)).rk_macho_check; cls.fn.argtypes=[ctypes.c_char_p,ctypes.POINTER(Info)]; cls.fn.restype=ctypes.c_int
        cls.path=path/'fixture'
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def check(self,data):
        self.path.write_bytes(data);info=Info();return self.fn(str(self.path).encode(),ctypes.byref(info)),info
    def test_device(self):
        rc,i=self.check(binary());self.assertEqual(rc,0);self.assertEqual((i.platform,i.has_signature),(2,1))
    def test_nondevice(self):
        for d in (binary(platform=7),binary(cpu=7),binary(ft=1)):self.assertNotEqual(self.check(d)[0],0)
    def test_broken(self):
        for d in (b'',binary()[:-1],binary(cmdsize=8),binary(signature=False),binary(offset=1),binary(offset=10000)):
            self.assertNotEqual(self.check(d)[0],0)
if __name__=='__main__':unittest.main()
