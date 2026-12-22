import importlib.util
import pathlib
import tempfile
import json
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("scale",ROOT/"scripts/prepare-scale-fixture.py")
scale=importlib.util.module_from_spec(spec);spec.loader.exec_module(scale)
class ScaleFixture(unittest.TestCase):
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"Scale"
            self.assertEqual(scale.prepare(p),{"translation_units":387,"archives":3,"result":26048,"header_edit_result":26176})
            m=json.loads((p/"recompkit.json").read_text())
            paths=m["sources"]+[s for group in m["library_targets"] for s in group["sources"]]
            self.assertEqual(len(set(paths)),387)
            self.assertTrue(all((p/s).is_file() for s in paths))
            self.assertEqual(m["name"],"RKScaleLarge")
            self.assertIn("std::accumulate",(p/"math/unit_00.cpp").read_text())
            self.assertIn("add_executable(RKScaleLarge",(p/"CMakeLists.txt").read_text())
            with self.assertRaises(FileExistsError):scale.prepare(p)

    def test_xl_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"XL"
            self.assertEqual(scale.prepare(p,256),{"translation_units":771,"archives":3,"result":101248,"header_edit_result":101504})
            m=json.loads((p/"recompkit.json").read_text())
            self.assertEqual(m["name"],"RKScaleXL")
            self.assertEqual(sum(len(x["sources"]) for x in m["library_targets"])+len(m["sources"]),771)
            self.assertIn("std::accumulate",(p/"math/unit_240.cpp").read_text())
