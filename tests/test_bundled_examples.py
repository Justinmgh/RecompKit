import json,pathlib,subprocess,tempfile,unittest,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
class BundledExamples(unittest.TestCase):
    def test_library_and_large_project(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);obj=root/'libfactor.o';archive=root/'libfactor.a'
            subprocess.run(['cc','-c',str(ROOT/'examples/library/libfactor.c'),'-o',str(obj)],check=True)
            subprocess.run(['ar','rcs',str(archive),str(obj)],check=True)
            subprocess.run([sys.executable,str(ROOT/'scripts/prepare-examples.py'),str(root),str(archive)],check=True)
            fw=root/'fw/RKFx.framework';fw.mkdir(parents=True);(fw/'RKFx').write_bytes(b'x');(fw/'Info.plist').write_text('x')
            subprocess.run([sys.executable,str(ROOT/'scripts/prepare-examples.py'),str(root),str(archive),str(fw)],check=True)
            fd=json.loads((root/'project-framework/recompkit.json').read_text())
            self.assertEqual(fd['schema'],2);self.assertEqual(fd['embedded_frameworks'],['Vendor/RKFx.framework'])
            self.assertEqual(fd['resources'],['Assets','config.txt']);self.assertEqual(len(fd['library_targets']),2)
            self.assertTrue((root/'project-framework/Vendor/RKFx.framework/RKFx').is_file())
            self.assertIn('rk_fx_value',(root/'project-framework/helper.c').read_text())
            self.assertIn('@"FrameworkExample":@"project-framework"',(ROOT/'src/main.m').read_text())
            # Compile both archive targets and the framework function, then
            # exercise the actual helper/math computation on the host.
            p=root/'project-framework'; objects=[]
            for target in fd['library_targets']:
                for name in target['sources']:
                    obj=p/(name.replace('/','_')+'.o')
                    flags=['-I'+str(p/inc) for inc in fd['include_dirs']+target['include_dirs']]
                    flags+=['-D'+k+'='+v for k,v in dict(fd['defines'],**target['defines']).items()]
                    subprocess.run(['cc','-std=c17',*flags,'-c',str(p/name),'-o',str(obj)],check=True)
                    objects.append(str(obj))
            for source in (p/'helper.c', ROOT/'examples/framework/rkfx.c'):
                obj=p/(source.stem+'.o')
                subprocess.run(['cc','-std=c17','-I'+str(p/'shared'),'-DRK_TARGET_VALUE=1','-c',str(source),'-o',str(obj)],check=True)
                objects.append(str(obj))
            harness=p/'test.cpp'
            harness.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
            exe=p/'test'
            subprocess.run(['c++','-std=c++20','-DRK_MULTIPLIER=12',str(harness),str(p/'math.cpp'),*objects,'-o',str(exe)],check=True)
            self.assertEqual(subprocess.check_output([exe]),b'876\n')
            rp=root/'project-resources'
            rd=json.loads((rp/'recompkit.json').read_text())
            self.assertEqual(rd['schema'],2)
            self.assertEqual(rd['resources'],['Assets','config.txt'])
            self.assertEqual(len(rd['library_targets']),2)
            self.assertEqual((rp/'Assets/sub/message.txt').read_text(),'resource-ok')
            self.assertEqual((rp/'config.txt').read_text(),'config-ok')
            self.assertIn('Resources OK',(rp/'main.m').read_text())
            for folder,expected,count in [('project-library',b'108\n',4),('project-large',b'384\n',36)]:
                p=root/folder;d=json.loads((p/'recompkit.json').read_text())
                self.assertEqual(len(d['sources']),count)
                main=p/'test.cpp';main.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
                objects=[]
                for name in d['sources']:
                    if not name.endswith('.c'):continue
                    o=p/(pathlib.Path(name).stem+'.o')
                    subprocess.run(['cc','-std=c17','-c',str(p/name),'-o',str(o)],check=True)
                    objects.append(str(o))
                exe=p/'test'
                subprocess.run(['c++','-std=c++20','-DRK_MULTIPLIER=12',str(main),str(p/'math.cpp'),*objects,
                                *[str(p/lib) for lib in d.get('static_libraries',[])],'-o',str(exe)],check=True)
                self.assertEqual(subprocess.check_output([exe]),expected)
if __name__=='__main__':unittest.main()
