"""Host sample checks; the device builder/cache itself still needs Apple validation."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]


class TargetSettingsFixture(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        dummy=self.root/"fixture.a"
        dummy.touch()  # unrelated LibraryExample asset, not used by this test
        subprocess.run([sys.executable,str(ROOT/"scripts/prepare-examples.py"),str(self.root),str(dummy)],check=True)
        self.project=self.root/"project-target-settings"
        self.manifest=json.loads((self.project/"recompkit.json").read_text())

    def tearDown(self):
        self.temp.cleanup()

    def flags(self, manifest, target):
        defines=dict(manifest["defines"],**target.get("defines",{}))
        includes=manifest["include_dirs"]+target.get("include_dirs",[])
        return ["-O"+target.get("optimization",manifest["optimization"]),
                *["-I"+str(self.project/d) for d in includes],
                *["-D"+k+"="+v for k,v in sorted(defines.items())]]

    def build(self, manifest):
        p=self.project
        app_objects=[]
        signatures={}
        archives=[]
        for target in [dict(sources=manifest["sources"]),*manifest["library_targets"]]:
            objects=[]
            flags=self.flags(manifest,target)
            for name in target["sources"]:
                if not name.endswith((".c",".cpp")):
                    continue # UIKit/Foundation require Apple; host exercises C and C++
                compiler="c++" if name.endswith(".cpp") else "cc"
                standard="-std=c++20" if compiler=="c++" else "-std=c17"
                args=[compiler,standard,*flags]
                pp=subprocess.check_output([*args,"-E",str(p/name)])
                signatures[name]=hashlib.sha256(json.dumps(args).encode()+b"\0"+pp).hexdigest()
                obj=p/(name.replace("/","_")+".o")
                subprocess.run([*args,"-c",str(p/name),"-o",str(obj)],check=True)
                objects.append(str(obj))
            if "name" in target:
                archive=p/(target["name"]+".a")
                subprocess.run(["ar","rcs",str(archive),*objects],check=True)
                archives.append(str(archive))
            else:
                app_objects=objects
        main=p/"host-test.cpp"
        main.write_text('#include <cstdio>\nextern "C" int rk_answer();\nint main(){std::printf("%d\\n",rk_answer());}\n')
        exe=p/"host-test"
        subprocess.run(["c++",str(main),*app_objects,*archives,"-o",str(exe)],check=True)
        return subprocess.check_output([exe]),signatures

    def test_schema2_target_settings_and_isolated_changes(self):
        m=self.manifest
        self.assertEqual(m["schema"],2)
        self.assertEqual(len(m["sources"]),4)
        self.assertEqual([len(t["sources"]) for t in m["library_targets"]],[2,2])
        result,initial=self.build(m)
        self.assertEqual(result,b"624\n")
        result,warm=self.build(m)
        self.assertEqual(warm,initial)
        altered=copy.deepcopy(m)
        altered["library_targets"][0]["optimization"]="2"
        result,changed=self.build(altered)
        self.assertEqual(result,b"624\n")
        self.assertEqual({name for name in initial if initial[name]!=changed[name]},set(m["library_targets"][0]["sources"]))
        altered["library_targets"][0]["defines"]["RK_TARGET_VALUE"]="3"
        result,changed_define=self.build(altered)
        self.assertEqual(result,b"648\n")
        self.assertEqual({name for name in changed if changed[name]!=changed_define[name]},set(m["library_targets"][0]["sources"]))

    def test_app_registration_and_existing_fixtures_unchanged(self):
        self.assertIn('@"TargetSettingsExample":@"project-target-settings"',(ROOT/"src/main.m").read_text())
        for folder in ("project-scale","project-stress","project-archive"):
            data=json.loads((self.root/folder/"recompkit.json").read_text())
            self.assertEqual(data["schema"],1)


if __name__=="__main__":unittest.main()
