import ctypes,pathlib,struct,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
def obj(cpu=0x100000c,platform=2,kind=1):
    command=struct.pack('<6I',0x32,24,platform,0x100000,0x120200,0)
    return struct.pack('<8I',0xfeedfacf,cpu,0,kind,1,len(command),0,0)+command
def member(name,body):
    header=f'{name:<16}{0:<12}{0:<6}{0:<6}{644:<8}{len(body):<10}\x60\n'.encode()
    return header+body+(b'\n' if len(body)%2 else b'')
def bsd(name,data):
    name=name.encode()+b'\0'
    return member('#1/'+str(len(name)),name+data)
class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();p=pathlib.Path(cls.tmp.name)
        lib=p/'archive.so';cls.path=p/'fixture.a'
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-shared','-fPIC',str(ROOT/'src/rk_archive.c'),'-o',str(lib)],check=True)
        cls.fn=ctypes.CDLL(str(lib)).rk_archive_check;cls.fn.argtypes=[ctypes.c_char_p,ctypes.POINTER(ctypes.c_uint)];cls.fn.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def check_archive(self,data):
        self.path.write_bytes(data);n=ctypes.c_uint();return self.fn(str(self.path).encode(),ctypes.byref(n)),n.value
    def test_bsd_and_gnu(self):
        for index in (bsd('__.SYMDEF SORTED',b'\0'*8),member('/',b'\0'*8)):
            self.assertEqual(self.check_archive(b'!<arch>\n'+index+bsd('long-object-name.o',obj())),(0,1))
    def test_reject_incompatible(self):
        index=member('/',b'\0'*8)
        for data in (obj(cpu=7),obj(platform=1),obj(platform=7),obj(kind=2),b'bitcode'):
            self.assertNotEqual(self.check_archive(b'!<arch>\n'+index+member('object.o/',data))[0],0)
    def test_missing_index_and_truncation(self):
        good=b'!<arch>\n'+member('/',b'\0'*8)+member('obj.o/',obj())
        for data in (b'!<thin>\n'+good[8:],good[:-1],b'!<arch>\n'+member('obj.o/',obj()),b'!<arch>\n'+member('/',b'\0'*8)):
            self.assertNotEqual(self.check_archive(data)[0],0)
if __name__=='__main__':unittest.main()
