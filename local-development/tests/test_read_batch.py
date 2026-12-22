import ctypes
import pathlib
import tempfile
import subprocess
import unittest
import struct
ROOT=pathlib.Path(__file__).resolve().parents[1]
C=r'''
#include "rk_read_batch.h"
#include <time.h>
#include "rk_archive.h"
typedef struct {
 atomic_uint seen[64], active, peak;
 int fail;
} Fixture;
static int work(size_t i,void *opaque){
 Fixture *f=opaque;
 atomic_fetch_add(&f->seen[i],1);
 unsigned a=atomic_fetch_add(&f->active,1)+1,old=atomic_load(&f->peak);
 while(a>old&&!atomic_compare_exchange_weak(&f->peak,&old,a)){}
 struct timespec delay={0,2000000};
 nanosleep(&delay,NULL);
 atomic_fetch_sub(&f->active,1);
 return f->fail&&i==2?7:f->fail&&i==5?9:0;
}
static int check_archive(size_t index,void *opaque){
 const char **paths=opaque;
 unsigned count=0;
 return rk_archive_check(paths[index],&count)||count!=1?9:0;
}
int run_archives(size_t count,const char **paths,unsigned workers,size_t *failed){
 return RKRunReadBatch(count,workers,check_archive,(void *)paths,NULL,failed);
}
int run(unsigned count,unsigned workers,int fail,unsigned *actual,size_t *failed,unsigned *peak){
 if(count>64)return -99;
 Fixture f;
 for(size_t i=0;i<64;i++)atomic_init(&f.seen[i],0);
 atomic_init(&f.active,0);atomic_init(&f.peak,0);f.fail=fail;
 int rc=RKRunReadBatch(count,workers,work,&f,actual,failed);
 *peak=atomic_load(&f.peak);
 if(workers>=1&&workers<=4)for(size_t i=0;i<count;i++)if(atomic_load(&f.seen[i])!=1)return -98;
 return rc;
}
'''
FALLBACK=r'''
#include <pthread.h>
#include <errno.h>
static int refused(pthread_t *t,const pthread_attr_t *a,void *(*f)(void *),void *p){
 (void)t;(void)a;(void)f;(void)p;return EAGAIN;
}
#define pthread_create refused
'''+C
class ReadBatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=pathlib.Path(cls.tmp.name)
        cls.libs=[]
        for i,source in enumerate((C,FALLBACK)):
            f=path/f"batch{i}.c";f.write_text(source)
            so=f.with_suffix(".so")
            subprocess.run(["cc","-Wall","-Wextra","-Werror","-shared","-fPIC","-pthread","-I",str(ROOT/"src"),str(f),str(ROOT/"src/rk_archive.c"),"-o",str(so)],check=True)
            lib=ctypes.CDLL(str(so));lib.run.argtypes=[ctypes.c_uint,ctypes.c_uint,ctypes.c_int,ctypes.POINTER(ctypes.c_uint),ctypes.POINTER(ctypes.c_size_t),ctypes.POINTER(ctypes.c_uint)];lib.run.restype=ctypes.c_int
            lib.run_archives.argtypes=[ctypes.c_size_t,ctypes.POINTER(ctypes.c_char_p),ctypes.c_uint,ctypes.POINTER(ctypes.c_size_t)]
            lib.run_archives.restype=ctypes.c_int
            cls.libs.append(lib)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def run_batch(self,n,w,fail=0,fallback=False):
        actual=ctypes.c_uint();failed=ctypes.c_size_t();peak=ctypes.c_uint()
        rc=self.libs[int(fallback)].run(n,w,fail,ctypes.byref(actual),ctypes.byref(failed),ctypes.byref(peak))
        return rc,actual.value,failed.value,peak.value
    def test_serial(self):
        rc,actual,_,peak=self.run_batch(20,1);self.assertEqual((rc,actual,peak),(0,1,1))
    def test_two_workers(self):
        rc,actual,_,peak=self.run_batch(32,2);self.assertEqual((rc,actual,peak),(0,2,2))
    def test_four_workers(self):
        rc,actual,_,peak=self.run_batch(32,4);self.assertEqual((rc,actual,peak),(0,4,4))
    def test_first_error_in_input_order(self):
        rc,actual,failed,peak=self.run_batch(32,2,1);self.assertEqual((rc,actual,failed,peak),(7,2,2,2))
    def test_thread_creation_fallback(self):
        rc,actual,_,peak=self.run_batch(20,4,fallback=True);self.assertEqual((rc,actual,peak),(0,1,1))
    def test_bounds(self):
        self.assertEqual(self.run_batch(0,4)[:2],(0,0))
        self.assertEqual(self.run_batch(1,4)[:2],(0,1))
        self.assertEqual(self.run_batch(10,0)[0],-1)
        self.assertEqual(self.run_batch(10,5)[0],-1)
    def test_real_archive_parser_batch(self):
        def member(name,data):
            header=(f"{name:<16}{0:<12}{0:<6}{0:<6}{0:<8}{len(data):<10}`\n").encode()
            self.assertEqual(len(header),60)
            return header+data+(b"\n" if len(data)%2 else b"")
        obj=struct.pack("<8I",0xfeedfacf,0x0100000c,0,1,1,24,0,0)+struct.pack("<6I",0x32,24,2,0,0,0)
        data=b"!<arch>\n"+member("/",b"1234")+member("unit.o/",obj)
        with tempfile.TemporaryDirectory() as d:
            paths=[]
            for i in range(12):
                p=pathlib.Path(d)/f"{i}.a";p.write_bytes(data);paths.append(str(p).encode())
            array=(ctypes.c_char_p*len(paths))(*paths)
            failed=ctypes.c_size_t()
            self.assertEqual(self.libs[0].run_archives(len(paths),array,2,ctypes.byref(failed)),0)
            pathlib.Path(paths[4].decode()).write_bytes(b"broken")
            pathlib.Path(paths[8].decode()).write_bytes(b"broken")
            self.assertEqual(self.libs[0].run_archives(len(paths),array,2,ctypes.byref(failed)),9)
            self.assertEqual(failed.value,4)
