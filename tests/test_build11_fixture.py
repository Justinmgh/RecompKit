"""Portable portion of the Build 11 device acceptance fixture."""
import json
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
PROJECT=ROOT/'examples/build11-compat'


class Build11Fixture(unittest.TestCase):
    def test_forced_include_preprocessed_bytes_and_archive(self):
        manifest=json.loads((PROJECT/'recompkit.json').read_text())
        self.assertEqual(manifest['system_libraries'],['z'])
        target=manifest['library_targets'][0]
        self.assertEqual(target['fp_contract'],'fast')
        with tempfile.TemporaryDirectory() as tmp:
            out=pathlib.Path(tmp)
            pp=out/'core.i'
            flags=['-std='+target['language_standards']['c'],'-O1','-ffp-contract='+target['fp_contract'],'-fvisibility='+target['visibility']]
            include_flags=[arg for p in manifest['forced_includes']+target['forced_includes']
                           for arg in ('-include',str(PROJECT/p))]
            subprocess.run(['cc',*flags,*include_flags,'-E',str(PROJECT/'core.c'),'-o',str(pp)],check=True)
            # Compile the exact preprocessed input without reapplying forced includes.
            subprocess.run(['cc',*flags,'-c',str(pp),'-o',str(out/'core.o')],check=True)
            pp_cpp=out/'compiler.ii'
            cpp_flags=['-std='+target['language_standards']['c++'],*flags[1:]]
            system_flags=[arg for p in target['system_include_dirs'] for arg in ('-isystem',str(PROJECT/p))]
            subprocess.run(['c++',*cpp_flags,*include_flags,*system_flags,'-E',str(PROJECT/'compiler.cpp'),'-o',str(pp_cpp)],check=True)
            subprocess.run(['c++',*cpp_flags,'-c',str(pp_cpp),'-o',str(out/'compiler.o')],check=True)
            subprocess.run(['ar','rcs',str(out/'libCore.a'),str(out/'core.o'),str(out/'compiler.o')],check=True)
            main=out/'main.c'
            main.write_text('#ifdef RK_TARGET\n#error Target flag leaked\n#endif\nextern int rk_core(void);\nint main(void){return rk_core()+RK_SHARED!=59;}\n')
            subprocess.run(['cc','-std=c17','-ffp-contract=off','-include',str(PROJECT/'shared.h'),
                            str(main),str(out/'libCore.a'),'-o',str(out/'check')],check=True)
            subprocess.run([str(out/'check')],check=True)
