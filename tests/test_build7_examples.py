import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
class Build7Examples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.root=pathlib.Path(cls.temp.name)
        obj=cls.root/'factor.o'
        lib=cls.root/'factor.a'
        subprocess.run(['cc','-c',str(ROOT/'examples/library/libfactor.c'),'-o',str(obj)],check=True)
        subprocess.run(['ar','rcs',str(lib),str(obj)],check=True)
        subprocess.run([sys.executable,str(ROOT/'scripts/prepare-examples.py'),str(cls.root),str(lib)],check=True)
    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()
    def manifest(self,folder):
        p=self.root/folder
        return p,json.loads((p/'recompkit.json').read_text())
    def compile_c(self,p,name,index):
        out=p/f'host-{index}.o'
        subprocess.run(['cc','-std=c17','-c',str(p/name),'-o',str(out)],check=True)
        return str(out)
    def host_archive(self,p,name,sources):
        objs=[self.compile_c(p,s,f'{name}-{i}') for i,s in enumerate(sources)]
        lib=p/f'host-{name}.a'
        subprocess.run(['ar','rcs',str(lib),*objs],check=True)
        return str(lib)
    def link_host_app(self,p,m,libs,expected):
        main=p/'host-test.cpp'
        main.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
        objs=[self.compile_c(p,s,f'app-{i}') for i,s in enumerate(m['sources']) if s.endswith('.c')]
        exe=p/'host-test'
        subprocess.run(['c++','-std=c++20','-DRK_MULTIPLIER=12',str(main),str(p/'math.cpp'),*objs,*libs,'-o',str(exe)],check=True)
        self.assertEqual(subprocess.check_output([exe]),expected)
    def test_source_library_and_ordered_targets(self):
        p,m=self.manifest('project-source-library')
        self.assertEqual(m['product_type'],'static_library')
        self.assertEqual(len(m['sources']),2)
        lib=self.host_archive(p,'standalone',m['sources'])
        p,m=self.manifest('project-archive')
        self.link_host_app(p,m,[lib],b'108\n')
        libs=[self.host_archive(p,t['name'],t['sources']) for t in m['library_targets']]
        self.assertEqual(len(libs),2)
        self.link_host_app(p,m,libs,b'108\n')
    def test_260_source_fixture(self):
        p,m=self.manifest('project-scale')
        all_sources=m['sources']+[s for t in m['library_targets'] for s in t['sources']]
        self.assertEqual(len(all_sources),260)
        self.assertEqual(len(set(all_sources)),260)
        libs=[self.host_archive(p,t['name'],t['sources']) for t in m['library_targets']]
        self.link_host_app(p,m,libs,b'3072\n')
    def test_1024_source_stress_fixture(self):
        p,m=self.manifest('project-stress')
        all_sources=m['sources']+[s for t in m['library_targets'] for s in t['sources']]
        self.assertEqual(len(all_sources),1024)
        self.assertEqual(len(set(all_sources)),1024)
        self.assertEqual([len(t['sources']) for t in m['library_targets']],[255]*4)
        # Verify the generated sum and archive linking on a real host compiler.
        libs=[self.host_archive(p,t['name'],t['sources']) for t in m['library_targets']]
        self.link_host_app(p,m,libs,b'12240\n')
    def test_intentional_failure_is_last_and_repairable(self):
        p,m=self.manifest('project-resume')
        self.assertEqual(len(m['sources']),13)
        self.assertEqual(m['sources'][-1],'finish.c')
        failed=subprocess.run(['cc','-c',str(p/'finish.c'),'-o',str(p/'finish.o')],capture_output=True)
        self.assertNotEqual(failed.returncode,0)
        self.assertIn(b'Intentional recovery test',failed.stderr)
        path=p/'finish.c';path.write_text('int rk_finished(void) { return 1; }\n')
        self.link_host_app(p,m,[],b'84\n')

if __name__=='__main__':unittest.main()
