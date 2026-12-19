import importlib.util,pathlib,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('compdb',ROOT/'scripts/manifest-from-compdb.py')
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
class ConverterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        (self.root/'a.c').touch();(self.root/'b.cpp').touch();(self.root/'inc').mkdir()
        self.entries=[dict(directory=str(self.root),file=n,arguments=['clang','-c',n,'-std='+s,'-O2','-Iinc','-DVALUE=7','-o',n+'.o'])
                      for n,s in [('a.c','c17'),('b.cpp','c++20')]]
    def tearDown(self):self.temp.cleanup()
    def convert(self):
        return mod.convert(self.root,self.entries,'Example','dev.test.example',['UIKit'],[])
    def test_supported(self):
        d=self.convert();self.assertEqual(d['sources'],['a.c','b.cpp']);self.assertEqual(d['defines'],{'VALUE':'7'});self.assertEqual(d['include_dirs'],['inc'])
    def test_reject_raw_flag(self):
        self.entries[0]['arguments'].append('-fplugin=foo')
        with self.assertRaises(ValueError):self.convert()
    def test_reject_divergent_options(self):
        self.entries[1]['arguments'].append('-O3')
        with self.assertRaises(ValueError):self.convert()
    def test_reject_wrong_standard(self):
        self.entries[1]['arguments'][3]='-std=c++17'
        with self.assertRaises(ValueError):self.convert()
if __name__=='__main__':unittest.main()
