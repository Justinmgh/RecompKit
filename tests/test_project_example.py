import hashlib,json,pathlib,shutil,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class ExampleTests(unittest.TestCase):
    def test_header_edit_changes_only_relevant_preprocessed_source(self):
        with tempfile.TemporaryDirectory() as d:
            project=pathlib.Path(d)
            for directory in (ROOT/'fixtures',ROOT/'examples/manifest'):
                for path in directory.iterdir():
                    if path.is_file():shutil.copyfile(path,project/path.name)
            manifest=json.loads((project/'recompkit.json').read_text())
            self.assertTrue(all((project/name).is_file() for name in manifest['sources']))
            main=project/'test.cpp'
            main.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
            def compile_and_run(expected):
                hashes={}
                objects=[]
                for name,compiler,lang,prelang in [('helper.c','cc','c','cpp-output'),('math.cpp','c++','c++','c++-cpp-output')]:
                    # GCC and Apple Clang both support the preprocessed C/C++ input modes.
                    standard='-std=c17' if lang=='c' else '-std=c++20'
                    pp=project/(name+'.pp');obj=project/(name+'.o')
                    subprocess.run([compiler,standard,'-DRK_MULTIPLIER=12','-E','-x',lang,str(project/name),'-o',str(pp)],check=True)
                    hashes[name]=hashlib.sha256(pp.read_bytes()).hexdigest()
                    subprocess.run([compiler,standard,'-c','-x',prelang,str(pp),'-o',str(obj)],check=True)
                    objects.append(str(obj))
                exe=project/'test'
                subprocess.run(['c++',str(main),*objects,'-o',str(exe)],check=True)
                self.assertEqual(subprocess.check_output([exe]),expected)
                return hashes
            initial=compile_and_run(b'84\n')
            self.assertEqual(compile_and_run(b'84\n'),initial)
            (project/'factor.h').write_text('#pragma once\n#define RK_FACTOR 8\n')
            changed=compile_and_run(b'96\n')
            self.assertNotEqual(initial['helper.c'],changed['helper.c'])
            self.assertEqual(initial['math.cpp'],changed['math.cpp'])
    def test_transitive_include_invalidation(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            (root/'leaf.h').write_text('#define VALUE 3\n')
            (root/'outer.h').write_text('#include "leaf.h"\n')
            (root/'dependent.c').write_text('#include "outer.h"\nint dependent(void){return VALUE;}\n')
            (root/'independent.c').write_text('int independent(void){return 9;}\n')
            def preprocess():
                return {name:hashlib.sha256(subprocess.check_output(
                    ['cc','-E','-x','c',str(root/name)])).hexdigest()
                    for name in ('dependent.c','independent.c')}
            before=preprocess()
            self.assertEqual(preprocess(),before)
            (root/'leaf.h').write_text('#define VALUE 7\n')
            after=preprocess()
            self.assertNotEqual(before['dependent.c'],after['dependent.c'])
            self.assertEqual(before['independent.c'],after['independent.c'])
    def test_versioned_artifact_references(self):
        name='RecompKit-0.8.0-build10-bootstrap.ipa'
        for path in ('scripts/package-linux.sh','scripts/bootstrap-macos.sh','.github/workflows/bootstrap-macos.yml','codemagic.yaml'):
            self.assertIn(name,(ROOT/path).read_text(),path)
if __name__=='__main__':unittest.main()
