import ctypes,pathlib,struct,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Info(ctypes.Structure):
    _fields_=[('platform',ctypes.c_uint),('minos',ctypes.c_uint),('sdk',ctypes.c_uint),('has_signature',ctypes.c_uint),
              ('install_name',ctypes.c_char*256),('dep_count',ctypes.c_uint),('deps',(ctypes.c_char*256)*64)]
def dylib_cmd(kind,name):
    raw=name.encode()+b'\0';raw+=b'\0'*(-(24+len(raw))%8)
    return struct.pack('<2I4I',kind,24+len(raw),24,0,0x10000,0x10000)+raw
def image(cmds,count,cpu=0x100000c,ft=6):
    return struct.pack('<8I',0xfeedfacf,cpu,0,ft,count,len(cmds),0,0)+cmds+b'\0'*64
def build(**kw):
    cpu=kw.pop('cpu',0x100000c);ft=kw.pop('ft',6);raw=kw.pop('raw',None)
    install=kw.get('install','@rpath/Foo.framework/Foo');deps=kw.get('deps',('/usr/lib/libSystem.B.dylib',))
    cmds=b'';count=0
    if kw.get('build',True):cmds+=struct.pack('<6I',0x32,24,kw.get('platform',2),kw.get('minos',0x100000),0x120000,0);count+=1
    for _ in range(kw.get('ids',1)):cmds+=dylib_cmd(0xd,install);count+=1
    for d in deps:cmds+=dylib_cmd(0xc,d);count+=1
    if kw.get('sign'):cmds+=struct.pack('<4I',0x1d,16,0,0);count+=1
    return image(cmds,count,cpu,ft)
class FrameworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();p=pathlib.Path(cls.tmp.name)
        lib=p/'fw.so'
        subprocess.run(['cc','-std=c11','-fsanitize=undefined','-fno-sanitize-recover=undefined','-shared','-fPIC','-Wall','-Wextra','-Werror',str(ROOT/'src/rk_framework.c'),'-o',str(lib)],check=True)
        so=ctypes.CDLL(str(lib))
        cls.dy=so.rk_dylib_check;cls.dy.argtypes=[ctypes.c_char_p,ctypes.POINTER(Info)]
        cls.fw=so.rk_framework_check;cls.fw.argtypes=[ctypes.c_char_p,ctypes.POINTER(Info)]
        cls.dep=so.rk_framework_dep_ok;cls.dep.argtypes=[ctypes.c_char_p,ctypes.POINTER(ctypes.c_char_p),ctypes.c_size_t]
        cls.p=p
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def framework(self,name='Foo',data=None,plist=True):
        d=self.p/f'{name}.framework'
        if d.exists():subprocess.run(['rm','-rf',str(d)])
        d.mkdir()
        (d/name).write_bytes(data if data is not None else build())
        if plist:(d/'Info.plist').write_text('<plist/>')
        return d
    def check(self,d):
        i=Info();return self.fw(str(d).encode(),ctypes.byref(i)),i
    def test_valid(self):
        rc,i=self.check(self.framework());self.assertEqual(rc,0)
        self.assertEqual((i.install_name,i.dep_count,i.platform),(b'@rpath/Foo.framework/Foo',1,2))
    def test_rejected_binaries(self):
        for label,data,code in (('not dylib',build(ft=2),2),('x86',build(cpu=7),2),('platform',build(platform=7),3),('new minos',build(minos=0x110000),4),
            ('no build',build(build=False),5),('install name',build(install='@rpath/Bar.framework/Bar'),6),('no id',build(ids=0),6),('two ids',build(ids=2),6),
            ('fat',b'\xca\xfe\xba\xbe'+b'\0'*60,2),('short',build()[:40],5),('empty',b'\0'*32,2),('too many deps',build(deps=['/usr/lib/a']*65),7)):
            with self.subTest(label):self.assertEqual(self.check(self.framework(data=data))[0],code)
    def test_truncated_and_corrupt_never_crash(self):
        good=build()
        for cut in range(0,len(good)):self.check(self.framework(data=good[:cut]))
        for off in range(0,len(good)-64):
            bad=bytearray(good);bad[off]^=0xff;self.check(self.framework(data=bytes(bad)))
    def test_structure(self):
        self.assertNotEqual(self.check(self.framework(plist=False))[0],0)
        for bad in ('foo.fw','1Foo.framework','Fo o.framework','.framework'):
            d=self.p/bad;d.mkdir(exist_ok=True);self.assertNotEqual(self.check(d)[0],0)
        d=self.framework();(d/'Foo').unlink();(d/'Foo').symlink_to(self.p/'Foo.framework/Info.plist')
        self.assertNotEqual(self.check(d)[0],0)
        d=self.framework('Lnk');(d/'Info.plist').unlink();(d/'Info.plist').symlink_to(d/'Lnk')
        self.assertNotEqual(self.check(d)[0],0)
    def test_short_final_load_command(self):
        for kind in (0x0d,0x0c,0x80000018,0x8000001f,0x20,0x23):
            with self.subTest(kind=kind):
                cmds=struct.pack('<6I',0x32,24,2,0x100000,0x120000,0)+struct.pack('<2I',kind,8)
                self.assertNotEqual(self.check(self.framework(data=image(cmds,2)))[0],0)
    def test_non_ascii_dependency_rejected(self):
        self.assertNotEqual(self.check(self.framework(data=build(deps=['/usr/lib/é'])))[0],0)
    def test_lazy_dependency_collected(self):
        cmds=struct.pack('<6I',0x32,24,2,0x100000,0x120000,0)+dylib_cmd(0xd,'@rpath/Foo.framework/Foo')+dylib_cmd(0x20,'@rpath/Bar.framework/Bar')
        rc,i=self.check(self.framework(data=image(cmds,3)))
        self.assertEqual(rc,0)
        self.assertEqual(i.dep_count,1)
        self.assertEqual(i.deps[0].value,b'@rpath/Bar.framework/Bar')
    def test_dependency_policy(self):
        stems=(ctypes.c_char_p*2)(b'Foo',b'Bar')
        ok=lambda s:self.dep(s.encode(),stems,2)
        self.assertTrue(all(ok(x) for x in ('/usr/lib/libc++.1.dylib','/System/Library/Frameworks/UIKit.framework/UIKit','@rpath/Bar.framework/Bar')))
        self.assertFalse(any(ok(x) for x in ('@rpath/Baz.framework/Baz','/opt/x.dylib','@loader_path/x','/usr/lib/../../x','/Users/me/Foo','@rpath/Foo.framework/../x')))
class DriverTests(unittest.TestCase):
    def test_preflight_driver_builds_and_reports_reasons(self):
        with tempfile.TemporaryDirectory() as d:
            exe=pathlib.Path(d)/'drv'
            subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'src'),str(ROOT/'tests/framework_check_driver.c'),str(ROOT/'src/rk_framework.c'),'-o',str(exe)],check=True)
            junk=pathlib.Path(d)/'junk';junk.write_bytes(b'\0'*64)
            self.assertEqual(subprocess.run([exe,'dylib',str(junk)]).returncode,2)
            self.assertEqual(subprocess.run([exe,'dylib',str(junk)+'x']).returncode,1)
            self.assertEqual(subprocess.run([exe,'bogus',str(junk)]).returncode,64)
if __name__=='__main__':unittest.main()
