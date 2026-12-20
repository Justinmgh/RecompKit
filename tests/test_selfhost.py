import filecmp, importlib.util, json, pathlib, subprocess, sys, tempfile, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prebuilt", ROOT / "scripts/prebuilt-toolchain.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)
KEY = "b" * 64
SCRIPT = ROOT / "scripts/prepare-selfhost.py"


class SelfHostTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        source = self.root / "source"
        for name in cache.REQUIRED | {cache.LIB + "libLLVMCore.a", cache.LIB + "libLLVMSupport.a", cache.HEADERS + "nested/h.h"}:
            p = source / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(name.encode())
        self.toolchain = self.root / "tc"
        cache.stage(source, self.toolchain, KEY)

    def run_tool(self, out, key=KEY, toolchain=None):
        return subprocess.run([sys.executable, str(SCRIPT), str(toolchain or self.toolchain), key, str(out)],
                              capture_output=True, text=True)

    def test_project_is_deterministic_and_complete(self):
        a, b = self.root / "a", self.root / "b"
        self.assertEqual(self.run_tool(a).returncode, 0)
        self.assertEqual(self.run_tool(b).returncode, 0)
        self.assertEqual(filecmp.dircmp(a, b).diff_files, [])
        self.assertEqual((a / "selfhost.lock.json").read_bytes(), (b / "selfhost.lock.json").read_bytes())
        m = json.loads((a / "recompkit.json").read_text())
        self.assertEqual(m["schema"], 2)
        self.assertEqual(m["static_libraries"][0], "libs/libioscc.a")
        self.assertEqual(m["static_libraries"][1:], ["libs/llvm/libLLVMCore.a", "libs/llvm/libLLVMSupport.a"])
        self.assertIn("src/main.m", m["sources"])
        self.assertEqual(sorted(m["sources"]), m["sources"])
        for path in m["sources"] + m["static_libraries"]:
            self.assertTrue((a / path).is_file(), path)
        self.assertTrue((a / "include/ioscc.h").is_file())
        self.assertTrue((a / "toolchain/lib/clang/22/include/nested/h.h").is_file())
        for lic in ("LICENSE-RecompKit.txt", "LICENSE-ios-compiler.txt", "LICENSE-LLVM.txt"):
            self.assertTrue((a / lic).is_file())
        # Every source file the app compiles must exist and nothing may be a symlink.
        self.assertFalse(any(p.is_symlink() for p in a.rglob("*")))
        self.assertEqual(m["bundle_id"], "dev.recompkit.selfhost")

    def test_refuses_wrong_key_tampering_and_existing_output(self):
        out = self.root / "out"
        self.assertNotEqual(self.run_tool(out, key="c" * 64).returncode, 0)
        self.assertFalse(out.exists())
        (self.toolchain / "ioscc.h").write_text("tampered")
        self.assertNotEqual(self.run_tool(out).returncode, 0)
        self.assertFalse(out.exists())
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".rk-selfhost-")], [])
        existing = self.root / "existing"
        existing.mkdir()
        (existing / "keep").write_text("x")
        self.assertEqual(self.run_tool(existing).returncode, 2)
        self.assertEqual((existing / "keep").read_text(), "x")


if __name__ == "__main__":
    unittest.main()
