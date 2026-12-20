import importlib.util, json, pathlib, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts/prepare-generated.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


class GeneratedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)
        (self.root / "config.h.in").write_text("#define VERSION \"@VERSION@\"\n#cmakedefine HAVE_X 1\n#cmakedefine HAVE_Y\r\n")
        self.spec = self.root / "gen.json"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, outputs):
        self.spec.write_text(json.dumps({"schema": 1, "outputs": outputs}))

    def run_gen(self, **kw):
        return gen.prepare(self.root, self.spec, **kw)

    def outputs(self):
        return [{"path": "gen/v.h", "op": "write", "content": "#define V 1\n"},
                {"path": "gen/config.h", "op": "configure", "from": "config.h.in", "vars": {"VERSION": "2.0", "HAVE_X": "1"}}]

    def test_deterministic_and_configure(self):
        self.write(self.outputs())
        first = self.run_gen()
        text = (self.root / "gen/config.h").read_text()
        self.assertIn('#define VERSION "2.0"', text)
        self.assertIn("#define HAVE_X 1", text)
        self.assertIn("/* #undef HAVE_Y */", text)
        self.assertNotIn("\r", text)
        self.assertEqual(self.run_gen(), first)
        self.assertEqual(self.run_gen(check=True), first)

    def test_check_detects_stale_and_missing(self):
        self.write(self.outputs())
        with self.assertRaises(gen.GenError):
            self.run_gen(check=True)
        self.run_gen()
        (self.root / "gen/v.h").write_text("changed")
        with self.assertRaises(gen.GenError):
            self.run_gen(check=True)

    def test_refuses_to_overwrite_user_file(self):
        (self.root / "gen").mkdir()
        (self.root / "gen/v.h").write_text("mine")
        self.write(self.outputs())
        with self.assertRaises(gen.GenError):
            self.run_gen()
        self.assertEqual((self.root / "gen/v.h").read_text(), "mine")
        self.assertFalse((self.root / "gen/config.h").exists())
        self.run_gen(force=True)
        self.assertEqual((self.root / "gen/v.h").read_text(), "#define V 1\n")

    def test_regenerates_when_unchanged_since_lock(self):
        self.write(self.outputs())
        self.run_gen()
        out = self.outputs()
        out[0]["content"] = "#define V 2\n"
        self.write(out)
        self.run_gen()
        self.assertEqual((self.root / "gen/v.h").read_text(), "#define V 2\n")

    def test_rejections(self):
        outside = pathlib.Path(self.temp.name + "-x")
        outside.mkdir()
        (self.root / "link").symlink_to(outside, target_is_directory=True)
        (self.root / "bad.in").write_text("@MISSING@")
        cases = [
            [{"path": "../x.h", "op": "write", "content": ""}],
            [{"path": "/abs.h", "op": "write", "content": ""}],
            [{"path": "link/x.h", "op": "write", "content": ""}],
            [{"path": "a b.h", "op": "write", "content": ""}],
            [{"path": "a.h", "op": "write", "content": ""}, {"path": "A.h", "op": "write", "content": ""}],
            [{"path": "a.h", "op": "copy", "from": "../etc"}],
            [{"path": "a.h", "op": "copy", "from": "nope.in"}],
            [{"path": "a.h", "op": "configure", "from": "bad.in", "vars": {}}],
            [{"path": "a.h", "op": "run", "content": "rm -rf /"}],
            [{"path": "a.h", "op": "write", "content": "x" * ((8 << 20) + 1)}],
        ]
        for outputs in cases:
            with self.subTest(outputs=str(outputs)[:60]):
                self.write(outputs)
                with self.assertRaises(gen.GenError):
                    self.run_gen()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / "a.h").exists())
        outside.rmdir() if not any(outside.iterdir()) else None

    def test_failure_leaves_no_partial_output(self):
        out = self.outputs() + [{"path": "gen/bad.h", "op": "configure", "from": "config.h.in", "vars": {}}]
        self.write(out)
        with self.assertRaises(gen.GenError):
            self.run_gen()
        self.assertFalse((self.root / "gen").exists())
        self.assertFalse((self.root / gen.LOCK).exists())


if __name__ == "__main__":
    unittest.main()
