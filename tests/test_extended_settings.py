import importlib.util
import pathlib
import tempfile
import unittest
import shutil
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(filename, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


preflight = load("preflight-cmake-project.py", "extended_preflight")
compiler = preflight.compiler
exporter = load("export-portable-project.py", "extended_export")


class TestExtendedSettings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()
        self.write("app.cpp", "int app() { return 7; }")
        self.write("lib/core.cpp", "int core() { return 2; }")
        self.write("headers/shared.h", "#define FORCED 7\n")
        self.write("headers/core.h", "#define CORE 2\n")
        self.entries = [self.command("app.cpp")]

    def write(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def command(self, name, *flags):
        return {"directory": str(self.root), "file": name,
                "arguments": ["clang++", "-c", name, "-std=c++20", "-O2", *flags]}

    def convert(self, **kw):
        return compiler.convert(self.root, self.entries, "Sample", "dev.example.sample",
                                ["UIKit"], [], **kw)

    def test_forced_file_and_order(self):
        self.entries = [self.command("app.cpp", "-include", "headers/shared.h", "-include", "headers/core.h")]
        data = self.convert()
        self.assertEqual(data["schema"], 2)
        self.assertEqual(data["forced_includes"], ["headers/shared.h", "headers/core.h"])

    def test_forced_absolute_path_normalized(self):
        self.entries = [self.command("app.cpp", "-include", str(self.root / "headers/shared.h"))]
        self.assertEqual(self.convert()["forced_includes"], ["headers/shared.h"])

    def test_forced_missing_or_traversal_or_directory(self):
        for path in ("missing.h", "../missing.h", "headers"):
            self.entries = [self.command("app.cpp", "-include", path)]
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                self.convert()

    def test_forced_link_rejected(self):
        (self.root / "headers/link.h").symlink_to("shared.h")
        self.entries = [self.command("app.cpp", "-include", "headers/link.h")]
        with self.assertRaises(ValueError):
            self.convert()

    def test_duplicate_forced_rejected(self):
        self.entries = [self.command("app.cpp", "-include", "headers/shared.h", "-include", "headers/shared.h")]
        with self.assertRaises(ValueError):
            self.convert()

    def test_allowlisted_options(self):
        self.entries = [self.command("app.cpp", "-fwrapv", "-fno-omit-frame-pointer", "-fno-strict-aliasing")]
        self.assertEqual(self.convert()["compiler_options"],
                         ["-fwrapv", "-fno-omit-frame-pointer", "-fno-strict-aliasing"])

    def test_unknown_options_still_rejected(self):
        for flag in ("-ffast-math", "-fplugin=evil", "-fno-rtti", "-fno-wrapv"):
            self.entries = [self.command("app.cpp", flag)]
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                self.convert()

    def test_duplicate_option_rejected(self):
        self.entries = [self.command("app.cpp", "-fwrapv", "-fwrapv")]
        with self.assertRaises(ValueError):
            self.convert()

    def test_target_append_and_option_replacement(self):
        self.entries = [
            self.command("app.cpp", "-include", "headers/shared.h", "-fwrapv"),
            self.command("lib/core.cpp", "-include", "headers/shared.h", "-include", "headers/core.h")]
        data = self.convert(library_targets=["Core=lib/*"], per_target_settings=True)
        target = data["library_targets"][0]
        self.assertEqual(data["compiler_options"], ["-fwrapv"])
        self.assertEqual(target["compiler_options"], [])
        self.assertEqual(target["forced_includes"], ["headers/core.h"])

    def test_target_cannot_remove_common_forced_include(self):
        self.entries = [self.command("app.cpp", "-include", "headers/shared.h"), self.command("lib/core.cpp")]
        with self.assertRaisesRegex(ValueError, "forced includes"):
            self.convert(library_targets=["Core=lib/*"], per_target_settings=True)

    def test_link_settings_explicit_and_schema2(self):
        data = self.convert(system_libraries=["z", "sqlite3"], weak_frameworks=["Metal"])
        self.assertEqual(data["schema"], 2)
        self.assertEqual(data["system_libraries"], ["z", "sqlite3"])
        self.assertEqual(data["weak_frameworks"], ["Metal"])

    def test_link_settings_reject_invalid(self):
        for options in ({"system_libraries": ["-lz"]}, {"system_libraries": ["z", "z"]},
                        {"weak_frameworks": ["UIKit"]}, {"weak_frameworks": ["Metal", "metal"]}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.convert(**options)

    def test_static_archive_rejects_link_options(self):
        with self.assertRaises(ValueError):
            compiler.convert(self.root, self.entries, "Sample", "dev.example.sample",
                             [], [], product_type="static_library", system_libraries=["z"])

    def test_combined_preflight_forwards_options(self):
        target = {"name": "Sample", "type": "EXECUTABLE",
                  "sources": [{"path": "app.cpp", "compileGroupIndex": 0}],
                  "compileGroups": [{"language": "CXX"}],
                  "link": {"language": "CXX", "commandFragments": [{"fragment": "-lz -weak_framework Metal", "role": "libraries"}]}}
        report = preflight.preflight(self.root, self.entries, target, name="Sample", bundle_id="dev.example.sample",
                                     system_libraries=["z"], weak_frameworks=["Metal"])
        self.assertTrue(report["compile"]["compatible"])
        self.assertEqual(report["status"], "needs_link_and_device_review")

    def test_export_includes_forced_files_not_in_include_dirs(self):
        import json
        self.entries = [self.command("app.cpp", "-include", "headers/shared.h"),
                        self.command("lib/core.cpp", "-include", "headers/shared.h", "-include", "headers/core.h")]
        data = self.convert(library_targets=["Core=lib/*"], per_target_settings=True)
        self.write("recompkit.json", json.dumps(data))
        _, report = exporter.plan(self.root)
        self.assertIn("headers/shared.h", report["files"])
        self.assertIn("headers/core.h", report["files"])

    @unittest.skipUnless(shutil.which("g++"), "GCC unavailable")
    def test_real_host_forced_header_and_codegen_two_phase(self):
        # C++ real host compilation: header intentionally has no include guard.
        self.write("headers/shared.h", "struct Forced { int value; };\n#define FORCED 7\n")
        path = self.write("app.cpp", "#include <climits>\nint wrap(int x){return x+1 < x;}\n"
                          "int main(){Forced x{FORCED};return x.value==7 && wrap(INT_MAX) ? 0 : 1;}\n")
        flags = ["-std=c++20", "-O2", "-fwrapv", "-fno-strict-aliasing", "-fno-omit-frame-pointer"]
        pp = self.root / "app.ii"
        exe = self.root / "app"
        subprocess.run(["g++", *flags, "-include", str(self.root / "headers/shared.h"),
                        "-E", str(path), "-o", str(pp)], check=True, capture_output=True)
        # Reusing -include here would be wrong; its declarations are already in the stream.
        subprocess.run(["g++", *flags, "-x", "c++-cpp-output", str(pp), "-o", str(exe)], check=True, capture_output=True)
        subprocess.run([str(exe)], check=True, capture_output=True)


    def test_device_fixture_manifest_export(self):
        fixture = load("prepare-extended-fixture.py", "extended_fixture")
        root = self.root / "fixture"
        info = fixture.prepare(root)
        self.assertEqual(info, {"sources": 3, "archives": 1, "expected": 42, "target_header_edit_expected": 43})
        destination = self.root / "export"
        lock = exporter.export(root, destination)
        self.assertEqual(lock["source_count"], 3)
        self.assertEqual(exporter.verify(destination)["status"], "verified_contents")
        with self.assertRaises(FileExistsError):
            fixture.prepare(root)

    @unittest.skipUnless(shutil.which("g++") and shutil.which("ar"), "C++ compiler or ar unavailable")
    def test_device_fixture_host_cpp_and_zlib(self):
        fixture = load("prepare-extended-fixture.py", "extended_fixture_host")
        root = self.root / "fixture"
        fixture.prepare(root)
        probe = subprocess.run(["g++", "-x", "c++", "-", "-lz", "-o", str(self.root / "probe")],
                               input="#include <zlib.h>\nint main(){return compressBound(1)==0;}\n",
                               text=True, capture_output=True)
        if probe.returncode:
            self.skipTest("host zlib development headers/library unavailable")
        def run(*args):
            return subprocess.run(args, cwd=root, check=True, capture_output=True, text=True)
        def compile_one(source, name, forced, options):
            pp = self.root / (name + ".ii")
            obj = self.root / (name + ".o")
            base = ["g++", "-std=c++20", "-O2", *options]
            pp_flags = [flag for header in forced for flag in ("-include", header)]
            run(*base, *pp_flags, "-E", source, "-o", str(pp))
            run(*base, "-c", "-x", "c++-cpp-output", str(pp), "-o", str(obj))
            return obj
        app = compile_one("app/check.cpp", "check", ["config/shared.h"],
                          ["-fwrapv","-fno-strict-aliasing","-fno-omit-frame-pointer"])
        main = self.write("host-main.cpp", '#include <iostream>\nint app_result();\nint main(){std::cout << app_result() << "\\n";}\n')
        lib = self.root / "libcore.a"
        exe = self.root / "extended"
        def build_core_and_link():
            core = compile_one("core/core.cpp", "core", ["config/shared.h", "config/core.h"], [])
            run("ar", "rcs", str(lib), str(core))
            run("g++", str(main), str(app), str(lib), "-lz", "-o", str(exe))
            return run(str(exe)).stdout.strip()
        self.assertEqual(build_core_and_link(), "42")
        (root / "config/core.h").write_text("#define RK_CORE 3\nstruct RKForcedCore { int value; };\n")
        self.assertEqual(build_core_and_link(), "43")


if __name__ == "__main__":
    unittest.main()
