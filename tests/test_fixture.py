import pathlib,subprocess,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class FixtureTests(unittest.TestCase):
    def test_base_and_incremental_result(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); helper=p/'helper.o'; main=p/'main.cpp'; exe=p/'test'
            main.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
            subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-c',str(ROOT/'fixtures/helper.c'),'-o',str(helper)],check=True)
            fixed=helper.read_bytes()
            for multiplier,expected in [(6,b'42\n'),(12,b'84\n')]:
                subprocess.run(['c++','-std=c++20','-Wall','-Wextra','-Werror',f'-DRK_MULTIPLIER={multiplier}',str(ROOT/'fixtures/math.cpp'),str(main),str(helper),'-o',str(exe)],check=True)
                self.assertEqual(subprocess.check_output([exe]),expected)
                self.assertEqual(helper.read_bytes(),fixed)
if __name__=='__main__':unittest.main()
