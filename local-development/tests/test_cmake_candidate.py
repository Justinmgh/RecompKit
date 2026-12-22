import importlib.util,json,pathlib,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location("candidate",ROOT/"scripts/cmake-to-recompkit.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class CMakeCandidate(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=pathlib.Path(self.temp.name)
        refs=[];self.entries=[]
        # Shared folder deliberately defeats simple directory globs.
        for name,kind,src,deps in [('App','EXECUTABLE','one.cpp',['Lib']),('Lib','STATIC_LIBRARY','two.cpp',[])]:
            (self.root/src).write_text('int test(){return 1;}')
            self.entries.append(dict(directory=str(self.root),file=src,arguments=['clang','-c',src,'-std=c++20','-O1','-o',src+'.o']))
            file=name+'.json';refs.append(dict(name=name,id=name,jsonFile=file))
            (self.root/file).write_text(json.dumps(dict(id=name,name=name,type=kind,dependencies=[dict(id=d) for d in deps],link=dict(commandFragments=[]),compileGroups=[dict(language='CXX')],sources=[dict(path=src,compileGroupIndex=0)])))
        self.model=self.root/'model.json';self.model.write_text(json.dumps(dict(kind='codemodel',version=dict(major=2),configurations=[dict(name='Release',targets=refs)])))
    def run_candidate(self):
        return m.candidate(self.root,self.model,'Release','App',self.entries,name='App',bundle_id='dev.test.app')
    def test_exact_owners(self):
        r=self.run_candidate()
        self.assertEqual(r['manifest']['sources'],['one.cpp'])
        self.assertEqual(r['manifest']['library_targets'][0]['sources'],['two.cpp'])
        self.assertEqual(r['status'],'candidate_requires_link_and_device_review')
    def test_missing_command(self):
        self.entries.pop()
        with self.assertRaisesRegex(ValueError,'missing compile commands'):self.run_candidate()
    def test_duplicate_command(self):
        self.entries.append(self.entries[0])
        with self.assertRaisesRegex(ValueError,'multiple compile commands'):self.run_candidate()
    def test_unrelated_command(self):
        (self.root/'three.cpp').touch()
        self.entries.append(dict(directory=str(self.root),file='three.cpp',arguments=['unsupported']))
        self.assertEqual(self.run_candidate()['ignored_unselected_commands'],1)
    def test_generated_missing(self):
        t=self.root/'Lib.json';d=json.loads(t.read_text());d['sources'].append(dict(path='generated.h',isGenerated=True));t.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'missing/unsupported inputs'):self.run_candidate()
    def test_explicit_framework_candidate(self):
        target=self.root/'App.json'
        data=json.loads(target.read_text())
        data['type']='SHARED_LIBRARY'
        target.write_text(json.dumps(data))
        self.entries[0]['arguments']+=['-fPIC','-ffp-contract=off','-march=armv8.2-a']
        with self.assertRaisesRegex(ValueError,'unsupported target type'):
            self.run_candidate()
        result=m.candidate(self.root,self.model,'Release','App',self.entries,name='Bridge',bundle_id='dev.test.bridge',framework_product=True)
        self.assertEqual(result['manifest']['product_type'],'framework')
        self.assertEqual(result['manifest']['schema'],2)
        self.assertEqual(result['manifest']['compiler_options'],['-fPIC','-ffp-contract=off','-march=armv8.2-a'])
        self.assertEqual(result['manifest']['library_targets'][0]['compiler_options'],[])
    def test_framework_dependency_stays_blocked(self):
        target=self.root/'Lib.json'
        data=json.loads(target.read_text());data['type']='SHARED_LIBRARY';target.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError,'unsupported target type'):
            self.run_candidate()
