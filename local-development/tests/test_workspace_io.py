import ctypes, pathlib, subprocess, tempfile, unittest, os
ROOT=pathlib.Path(__file__).resolve().parents[1]
TOKEN=b"12345678-1234-1234-1234-123456789abc"
class WorkspaceIO(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.tmp.name)/"io.so"
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),"-x","c","-","-o",str(path)],input=b'#include "rk_workspace_io.h"\nint allowed(const char*p){return RKEditPathAllowed(p); }\nint create(const char*r,const char*p){return RKEditCreate(r,p); }\nint publish(const char*r,const char*p,const unsigned char*b,size_t n,const char*t){return RKEditPublishNew(r,p,b,n,t);}\nint save(const char*r,const char*p,const unsigned char*a,size_t n,const unsigned char*b,size_t m,const char*t){return RKEditSave(r,p,a,n,b,m,t);}\nint read_file(const char*r,const char*p,unsigned char*out,size_t cap,size_t*n){return RKEditRead(r,p,out,cap,n);}',check=True)
        cls.lib=ctypes.CDLL(str(path))
        cls.lib.save.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p]
        cls.lib.read_file.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)]
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.case=tempfile.TemporaryDirectory();self.addCleanup(self.case.cleanup)
        self.root=pathlib.Path(self.case.name);(self.root/"src").mkdir();self.file=self.root/"src/a.cpp";self.file.write_bytes(b"old")
    def save(self,p=b"src/a.cpp",old=b"old",new=b"new",token=TOKEN):
        return self.lib.save(os.fsencode(self.root),p,old,len(old),new,len(new),token)
    def test_allowed(self):
        for p in (b"src/a.cpp",b"CMakeLists.txt",b"recompkit.json",b"Assets/message.txt"):self.assertEqual(self.lib.allowed(p),1)
        for p in (b"../a.cpp",b"/a.cpp",b"src//a.cpp",b"src/.git/a.cpp",b"src/a.a",b"src/a\x00",b"portable.lock.json",b"PORTABLE.LOCK.JSON",b"src/../a.cpp",b"src\\a.cpp"):self.assertEqual(self.lib.allowed(p),0)
    def test_save(self):
        self.assertEqual(self.save(),0);self.assertEqual(self.file.read_bytes(),b"new");self.assertEqual(list((self.root/"src").iterdir()),[self.file])
    def test_conflict(self):
        self.file.write_bytes(b"external");self.assertEqual(self.save(),2);self.assertEqual(self.file.read_bytes(),b"external")
    def test_links(self):
        self.file.unlink();other=self.root/"other.cpp";other.write_bytes(b"old");self.file.symlink_to(other)
        self.assertNotEqual(self.save(),0);self.assertEqual(other.read_bytes(),b"old")
        (self.root/"linked").symlink_to(self.root/"src",target_is_directory=True)
        self.assertNotEqual(self.save(p=b"linked/a.cpp"),0)
    def test_missing_empty_and_bound(self):
        self.file.unlink();self.assertNotEqual(self.save(),0)
        self.file.write_bytes(b"");self.assertEqual(self.save(old=b"",new=b""),0)
        self.assertNotEqual(self.save(old=b"",new=b"x"*(1024*1024+1)),0)
        self.assertEqual(self.file.read_bytes(),b"")
    def test_fifo_refused_without_blocking(self):
        self.file.unlink();os.mkfifo(self.file);self.assertNotEqual(self.save(),0)
    def test_read(self):
        buffer=ctypes.create_string_buffer(8);n=ctypes.c_size_t()
        self.assertEqual(self.lib.read_file(os.fsencode(self.root),b"src/a.cpp",buffer,8,ctypes.byref(n)),0)
        self.assertEqual(buffer.raw[:n.value],b"old")
        self.assertNotEqual(self.lib.read_file(os.fsencode(self.root),b"src/a.cpp",buffer,2,ctypes.byref(n)),0)
    def test_exclusive_temp(self):
        temp=self.root/"src"/(".rk-edit-"+TOKEN.decode());temp.write_bytes(b"other")
        self.assertNotEqual(self.save(),0);self.assertEqual(temp.read_bytes(),b"other");self.assertEqual(self.file.read_bytes(),b"old")

    def test_create(self):
        root=os.fsencode(self.root)
        self.assertEqual(self.lib.create(root,b"src/new.hpp"),0)
        self.assertEqual((self.root/"src/new.hpp").read_bytes(),b"")
        self.assertNotEqual(self.lib.create(root,b"src/a.cpp"),0)
        self.assertEqual(self.file.read_bytes(),b"old")
        self.assertNotEqual(self.lib.create(root,b"../outside.cpp"),0)

    def test_publish_new(self):
        root=os.fsencode(self.root)
        self.lib.publish.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_char_p,ctypes.c_size_t,ctypes.c_char_p]
        self.assertEqual(self.lib.publish(root,b"src/new.h",b"data",4,TOKEN),0)
        self.assertEqual((self.root/"src/new.h").read_bytes(),b"data")
        self.assertNotEqual(self.lib.publish(root,b"src/new.h",b"other",5,TOKEN),0)
        self.assertEqual((self.root/"src/new.h").read_bytes(),b"data")
