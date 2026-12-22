import ctypes
import io
import pathlib
import subprocess
import tempfile
import unittest
import zipfile

ROOT=pathlib.Path(__file__).resolve().parents[1]
VISITOR=ctypes.CFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_void_p)
class ZipImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        p=pathlib.Path(cls.tmp.name)
        src=p/"reader.c";lib=p/"reader.so"
        src.write_text('#include "rk_zip_import.h"\nint parse(const unsigned char *d,size_t n,RKZipImportVisitor v,void *ctx){return RKZipImport(d,n,v,ctx);}\nint choose(unsigned b,unsigned t,unsigned c){return RKChooseUpdate(b,t,c);}\n')
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-I",str(ROOT/"src"),str(src),"-lz","-o",str(lib)],check=True)
        dll=ctypes.CDLL(str(lib))
        cls.parse=dll.parse
        cls.choose=dll.choose
        cls.choose.argtypes=[ctypes.c_uint]*3
        cls.choose.restype=ctypes.c_int
        cls.parse.argtypes=[ctypes.c_char_p,ctypes.c_size_t,VISITOR,ctypes.c_void_p]
        cls.parse.restype=ctypes.c_int
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def make(self,name="Project/recompkit.json",value=b"hello",method=zipfile.ZIP_DEFLATED):
        b=io.BytesIO()
        with zipfile.ZipFile(b,"w",compression=method) as z:z.writestr(name,value)
        return b.getvalue()
    def run_zip(self,data):
        values=[]
        @VISITOR
        def visitor(name,n,content,size,directory,ctx):
            values.append((ctypes.string_at(name,n),ctypes.string_at(content,size),directory));return 0
        return self.parse(data,len(data),visitor,None),values
    def test_deflated_and_stored(self):
        for method in (zipfile.ZIP_DEFLATED,zipfile.ZIP_STORED):
            self.assertEqual(self.run_zip(self.make(method=method)),(0,[(b"Project/recompkit.json",b"hello",0)]))
    def test_path_escape(self):
        for path in ("../x","P/../../x","/x","P/./x","P//x","P\\x","C:/x"):
            with self.subTest(path=path):self.assertNotEqual(self.run_zip(self.make(path))[0],0)
    def test_corruption(self):
        data=bytearray(self.make(method=zipfile.ZIP_STORED))
        data[data.index(b"hello")]=ord("j")
        self.assertNotEqual(self.run_zip(bytes(data))[0],0)
    def test_symlink(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            info=zipfile.ZipInfo("P/link");info.create_system=3;info.external_attr=0o120777<<16
            z.writestr(info,"../../x")
        self.assertNotEqual(self.run_zip(buf.getvalue())[0],0)
    def test_size_bound(self):
        self.assertNotEqual(self.run_zip(self.make(value=b"x"*(8*1024*1024+1)))[0],0)
    def test_truncation(self):
        data=self.make()
        for n in (1,5,21,len(data)-1):self.assertNotEqual(self.run_zip(data[:n])[0],0)
    def test_multiple_files(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("P/recompkit.json","{}");z.writestr("P/src/main.m","hello");z.writestr("P/empty",b"")
        rc,files=self.run_zip(buf.getvalue())
        self.assertEqual(rc,0)
        self.assertEqual(len(files),3)
    def test_large_project_entries(self):
        for count,accepted in [(771,True),(2048,True),(2049,False)]:
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w") as z:
                for i in range(count):z.writestr(f"P/unit_{i:04d}.cpp","int x;")
            self.assertEqual(self.run_zip(buf.getvalue())[0]==0,accepted)
    def test_case_duplicate(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("P/A.txt","a");z.writestr("P/a.txt","b")
        self.assertNotEqual(self.run_zip(buf.getvalue())[0],0)
    def test_local_header_mismatch(self):
        data=bytearray(self.make())
        data[30]=ord("X")
        self.assertNotEqual(self.run_zip(bytes(data))[0],0)

    def test_update_missing(self):
        self.assertEqual(self.choose(0,0,0),0)
    def test_update_single_verified_base(self):
        self.assertEqual(self.choose(1,0,0),1)
    def test_update_applied_precedes_old_base(self):
        for bases in (0,1,2):
            self.assertEqual(self.choose(bases,1,0),2)
    def test_update_multiple_bases(self):
        self.assertEqual(self.choose(2,0,0),3)
    def test_update_manifest_only_conflict(self):
        self.assertEqual(self.choose(0,0,1),4)
        self.assertEqual(self.choose(1,0,1),4)
