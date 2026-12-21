import importlib.util
import json
import pathlib
import tempfile
import unittest

spec=importlib.util.spec_from_file_location("update",pathlib.Path(__file__).resolve().parents[1]/"scripts/prepare-update-plan.py")
update=importlib.util.module_from_spec(spec);spec.loader.exec_module(update)

class UpdatePlan(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=pathlib.Path(self.temp.name);self.base=root/"base";self.new=root/"new"
        (self.base/"src").mkdir(parents=True);(self.new/"replace-src").mkdir(parents=True)
        for directory,n in [(self.base,"13"),(self.new,"14")]:
            (directory/"recompkit.json").write_text(json.dumps({"name":"RecompKit"+n,"build":n,"bundle_id":"dev.recompkit.selfhost"+n}))
        (self.base/"src/main.m").write_text("old")
        (self.new/"replace-src/main.m").write_text("new")
        (self.new/"replace-src/extra.h").write_text("extra")
    def test_hash_binding(self):
        p=update.plan(self.base,self.new,["src/main.m","src/extra.h"])
        self.assertEqual(p["files"][0]["base_sha256"],update.digest(b"old"))
        self.assertEqual(p["files"][0]["sha256"],update.digest(b"new"))
        self.assertIsNone(p["files"][1]["base_sha256"])
    def test_traversal_and_duplicates(self):
        for names in [["src/../main.m"],["src/main.m","src/MAIN.m"],["scripts/main.m"]]:
            with self.subTest(names=names),self.assertRaises(ValueError):update.plan(self.base,self.new,names)
    def test_symlink(self):
        (self.base/"src/extra.h").symlink_to(self.base/"missing")
        with self.assertRaises(ValueError):update.plan(self.base,self.new,["src/extra.h"])
    def test_payload_symlink(self):
        p=self.new/"replace-src/main.m";p.unlink();p.symlink_to(self.base/"src/main.m")
        with self.assertRaises(ValueError):update.plan(self.base,self.new,["src/main.m"])
    def test_version(self):
        (self.new/"recompkit.json").write_bytes((self.base/"recompkit.json").read_bytes())
        with self.assertRaises(ValueError):update.plan(self.base,self.new,["src/main.m"])
