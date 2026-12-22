import importlib.util,json,pathlib,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('plan',ROOT/'scripts/plan-cmake-workspace.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class CMakeWorkspace30(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=pathlib.Path(self.temp.name);refs=[]
        for name,kind,deps in [('App','EXECUTABLE',['Engine']),('Engine','SHARED_LIBRARY',['Base']),('Base','SHARED_LIBRARY',['Core']),('Core','STATIC_LIBRARY',[])]:
            file=name+'.json';refs.append(dict(name=name,id=name,jsonFile=file))
            (root/file).write_text(json.dumps(dict(id=name,name=name,type=kind,dependencies=[dict(id=d) for d in deps],link=dict(commandFragments=[]),compileGroups=[dict(language='CXX')],sources=[dict(path=name+'.cpp',compileGroupIndex=0)])))
        self.model=root/'model.json';self.model.write_text(json.dumps(dict(kind='codemodel',version=dict(major=2),configurations=[dict(name='Release',targets=refs)])))
        self.edges={'Engine':['Base'],'Base':['Core'],'Core':[]}
    def test_graph(self):
        d=m.draft(self.model,'Release','App',[],['Engine'],self.edges)
        self.assertEqual([x['name'] for x in d['manifest_fields']['workspace_targets']],['Core','Base','Engine'])
    def test_missing_edge(self):
        self.edges.pop('Core')
        with self.assertRaises(ValueError):m.draft(self.model,'Release','App',[],['Engine'],self.edges)
    def test_unreachable(self):
        self.edges['Base']=[]
        with self.assertRaises(ValueError):m.draft(self.model,'Release','App',[],['Engine'],self.edges)
    def test_static_runtime(self):
        with self.assertRaises(ValueError):m.draft(self.model,'Release','App',[],['Core'],self.edges)
