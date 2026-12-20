import os,pathlib,random,re,resource,signal,struct,subprocess,sys,tempfile,unittest
from test_archive_write import object_file,parse_archive
ROOT=pathlib.Path(__file__).resolve().parents[1]
ITERATIONS=3000
def cc(out,sources,sanitize=False):
    flags=['-fsanitize=address,undefined','-fno-sanitize-recover=all','-O1'] if sanitize else []
    if sanitize and sys.platform.startswith('linux'): flags+=['-no-pie']
    subprocess.run(['cc','-std=c11','-g','-Wall','-Wextra','-Werror',*flags,'-I',str(ROOT/'src'),*map(str,sources),'-o',str(out)],check=True,timeout=120)
def index_of(archive):
    """Independent decoder: symbol name -> member name, from the Darwin ranlib table."""
    members=parse_archive(archive)
    _,table=members.pop(8)
    nbytes=struct.unpack_from('<I',table)[0]
    strings=table[8+nbytes:8+nbytes+struct.unpack_from('<I',table,4+nbytes)[0]]
    result={}
    for i in range(4,4+nbytes,8):
        s,m=struct.unpack_from('<II',table,i)
        result[strings[s:strings.index(b'\0',s)].decode()]=members[m][0]
    return result,list(members.values())
class ArchiveWriterRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir=pathlib.Path(cls.tmp.name)
        cls.tool=cls.dir/'write';cls.fuzz=cls.dir/'fuzz'
        cc(cls.tool,[ROOT/'tests/archive_write_driver.c',ROOT/'src/rk_archive_write.c',ROOT/'src/rk_archive.c'],sanitize=sys.platform.startswith('linux'))
        if sys.platform.startswith('linux'):
            cc(cls.fuzz,[ROOT/'tests/archive_write_fuzz_driver.c',ROOT/'src/rk_archive_write.c',ROOT/'src/rk_archive.c'],sanitize=True)
        cls.plain=cls.dir/'plain'
        cc(cls.plain,[ROOT/'tests/archive_write_driver.c',ROOT/'src/rk_archive_write.c',ROOT/'src/rk_archive.c'])
    def setUp(self):
        self.work=tempfile.TemporaryDirectory();self.addCleanup(self.work.cleanup)
        self.root=pathlib.Path(self.work.name);self.out=self.root/'out.a'
    def objects(self,datas):
        paths=[]
        for i,d in enumerate(datas):
            p=self.root/f'in{i}.o';p.write_bytes(d);paths.append(p)
        return paths
    def run_tool(self,paths,tool=None,output=None,**kw):
        env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1')
        return subprocess.run([str(tool or self.tool),str(output or self.out),*map(str,paths)],capture_output=True,text=True,env=env,timeout=120,**kw)
    def test_roundtrip_random_objects(self):
        rng=random.Random(7);datas=[];expected={}
        for i in range(12):
            syms=[(f'_sym{i}_{j}',rng.choice([0x0f,0x0f,0x01,0x0e,0x03]),rng.randrange(0,5)) for j in range(rng.randrange(0,20))]
            data=object_file(syms)+b'x'*rng.randrange(0,9) # odd trailing sizes exercise member padding
            datas.append(data)
            for name,kind,value in syms:
                if kind in (0x0f,0x03) or (kind==0x01 and value):expected[name]=f'member-{i:04d}.o'
        r=self.run_tool(self.objects(datas));self.assertEqual(r.returncode,0,r.stderr)
        actual,members=index_of(self.out.read_bytes())
        self.assertEqual(actual,expected)
        self.assertEqual([m[1][:len(d)] for m,d in zip(members,datas)],datas)
        self.assertTrue(all(len(m[1])%8==0 for m in members))
    def test_deterministic_across_paths_and_runs(self):
        datas=[object_file([('_a',0x0f,0)]),object_file([('_b',0x0f,0)])]
        first=self.objects(datas);self.assertEqual(self.run_tool(first).returncode,0)
        other=self.root/'nested'/'elsewhere';other.mkdir(parents=True)
        second=[]
        for i,d in enumerate(datas):
            p=other/f'different-{i}.obj';p.write_bytes(d);os.utime(p,(1,1));second.append(p)
        out2=self.root/'out2.a';self.assertEqual(self.run_tool(second,output=out2).returncode,0)
        self.assertEqual(self.out.read_bytes(),out2.read_bytes())
    def test_failed_writes_leave_no_output(self):
        good=self.objects([object_file([('_a',0x0f,0)])])[0]
        bad=self.root/'bad.o';bad.write_bytes(b'x'*64)
        self.assertEqual(self.run_tool([good]).returncode,0);self.out.unlink()
        cases={'missing second':[good,self.root/'missing.o'],'directory':[good,self.root],'device':[good,'/dev/null'],
               'bad object':[good,bad]}
        for label,paths in cases.items():
            with self.subTest(label):
                self.assertEqual(self.run_tool(paths).returncode,1);self.assertFalse(self.out.exists())
        self.assertEqual(self.run_tool([good],output=self.root/'no-dir'/'out.a').returncode,1)
        link=self.root/'link.a';link.symlink_to(self.root/'target.a')
        self.assertEqual(self.run_tool([good],output=link).returncode,1)
        self.assertFalse((self.root/'target.a').exists())
    @unittest.skipUnless(sys.platform.startswith('linux'),'RLIMIT_FSIZE write-failure injection')
    def test_write_failure_removes_partial_output(self):
        paths=self.objects([object_file([(f'_s{i}',0x0f,0)]) for i in range(8)])
        def limit(size):
            def prepare():
                signal.signal(signal.SIGXFSZ,signal.SIG_IGN);resource.setrlimit(resource.RLIMIT_FSIZE,(size,size))
            return prepare
        self.assertEqual(self.run_tool(paths,tool=self.plain).returncode,0);full=self.out.stat().st_size;self.out.unlink()
        for size in (1,59,60,200,full//2,full-1):
            with self.subTest(limit=size):
                r=self.run_tool(paths,tool=self.plain,preexec_fn=limit(size))
                self.assertEqual(r.returncode,1,r.stderr);self.assertFalse(self.out.exists())
        self.assertEqual(self.run_tool(paths,tool=self.plain,preexec_fn=limit(full)).returncode,0)
    def test_size_limits_reject_before_creating_output(self):
        for sizes in ([513*1024*1024],[300*1024*1024,300*1024*1024]):
            paths=[]
            for i,size in enumerate(sizes):
                p=self.root/f'big{i}.o';p.write_bytes(object_file([('_x',0x0f,0)]))
                os.truncate(p,size);paths.append(p)
            with self.subTest(sizes=sizes):
                self.assertEqual(self.run_tool(paths).returncode,1);self.assertFalse(self.out.exists())
            for p in paths:p.unlink()
        one=self.objects([object_file([('_x',0x0f,0)])])[0]
        self.assertEqual(self.run_tool([one]*513).returncode,1);self.assertFalse(self.out.exists())
        self.assertEqual(self.run_tool([one]*512).returncode,0)
    def test_many_and_oversized_symbols(self):
        def many(count,width=8):
            return object_file([(f'_{i:0{width}d}',0x0f,0) for i in range(count)])
        r=self.run_tool(self.objects([many(100000)]));self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(len(index_of(self.out.read_bytes())[0]),100000);self.out.unlink()
        r=self.run_tool(self.objects([many(1000001)]));self.assertEqual(r.returncode,1);self.assertFalse(self.out.exists())
        r=self.run_tool(self.objects([object_file([('_'+'n'*(1<<20),0x0f,0)])]));self.assertEqual(r.returncode,0,r.stderr);self.out.unlink()
        r=self.run_tool(self.objects([object_file([('_'+'n'*(17<<20),0x0f,0)])]));self.assertEqual(r.returncode,1);self.assertFalse(self.out.exists())
    def test_symbol_table_field_overflows(self):
        base=bytearray(object_file([('_a',0x0f,0)]))
        # LC_SYMTAB fields start at offset 64: symoff, nsyms, stroff, strsize.
        for label,fields in {'stroff+strsize wraps':(None,None,0xfffffff0,0x20),'huge nsyms':(None,0x10000000,None,None),
                             'symoff wraps':(0xfffffff8,None,None,None),'huge strsize':(None,None,None,0xffffffff),
                             'nsyms 2^32-1':(None,0xffffffff,None,None)}.items():
            data=bytearray(base)
            for i,v in enumerate(fields):
                if v is not None:struct.pack_into('<I',data,64+4*i,v)
            with self.subTest(label):
                self.assertEqual(self.run_tool(self.objects([bytes(data)])).returncode,1);self.assertFalse(self.out.exists())
    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux sanitizer host test')
    def test_sanitized_mutation_fuzz(self):
        seed=self.root/'seed.o';companion=self.root/'companion.o'
        seed.write_bytes(object_file([('_first',0x0f,0),('_undefined',0x01,0),('_local',0x0e,0),('_common',0x01,4),('_alias',0x0b,8),('_target',0x0f,0)]))
        companion.write_bytes(object_file([('_second',0x0f,0)]))
        env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
        r=subprocess.run([str(self.fuzz),str(seed),str(companion),str(ITERATIONS),str(self.root)],capture_output=True,text=True,env=env,timeout=120)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(r.stderr,'')
        accepted,total=map(int,re.fullmatch(r'(\d+)/(\d+) accepted\n',r.stdout).groups())
        self.assertEqual(total,ITERATIONS);self.assertTrue(0<accepted<total)
if __name__=='__main__':unittest.main()
