import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "preflight-cmake-project.py"
spec = importlib.util.spec_from_file_location("preflight_cmake_project", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name).resolve()
        self.write("main.cpp", "int main() { return 0; }")
        self.target = {
            "name": "Sample", "type": "EXECUTABLE",
            "sources": [{"path": "main.cpp", "compileGroupIndex": 0}],
            "compileGroups": [{"language": "CXX"}],
            "link": {"language": "CXX", "commandFragments": [
                {"fragment": "-framework UIKit -lz", "role": "libraries"}]},
        }
        self.entries = [self.command("main.cpp")]

    def write(self, name, content=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def command(self, name, *flags):
        return {"directory": str(self.root), "file": name,
                "arguments": ["clang++", "-std=c++20", "-c", name, *flags]}

    def run_preflight(self, **kw):
        return module.preflight(self.root, self.entries, self.target,
                                name="Sample", bundle_id="dev.example.sample", **kw)

    def test_matching_inventory_never_claims_buildability(self):
        report = self.run_preflight()
        self.assertEqual(report["status"], "needs_link_and_device_review")
        self.assertTrue(report["compile"]["compatible"])
        self.assertEqual(report["link"]["compatibility"], "not_established")
        self.assertEqual(report["app_source_comparison"]["extra_in_app_manifest"], [])

    def test_unsupported_compile_flag_preserves_link_inventory(self):
        self.entries[0]["arguments"].append("-ffast-math")
        report = self.run_preflight()
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["compile"]["compatible"])
        self.assertIsNone(report["app_source_comparison"])
        self.assertEqual(len(report["link"]["ordered_inputs"]), 2)

    def test_missing_compiled_source_in_database(self):
        self.write("other.cpp")
        self.target["sources"].append({"path": "other.cpp", "compileGroupIndex": 0})
        report = self.run_preflight()
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["app_source_comparison"]["missing_from_app_manifest"], ["other.cpp"])

    def test_extra_compiled_source_in_database(self):
        self.write("other.cpp")
        self.entries.append(self.command("other.cpp"))
        report = self.run_preflight()
        self.assertEqual(report["app_source_comparison"]["extra_in_app_manifest"], ["other.cpp"])
        self.assertEqual(report["status"], "blocked")

    def test_library_targets_kept_separate(self):
        self.write("lib/helper.cpp")
        self.entries.append(self.command("lib/helper.cpp"))
        report = self.run_preflight(library_targets=["Helper=lib/*"])
        self.assertEqual(report["status"], "needs_link_and_device_review")
        self.assertEqual(report["app_source_comparison"]["library_targets_requiring_separate_review"],
                         [{"name": "Helper", "source_count": 1}])

    def library_fixture(self):
        self.write("lib/helper.cpp")
        self.entries.append(self.command("lib/helper.cpp"))
        return {"name": "Helper", "type": "STATIC_LIBRARY",
                "sources": [{"path": "lib/helper.cpp", "compileGroupIndex": 0}],
                "compileGroups": [{"language": "CXX"}]}

    def test_library_cross_check(self):
        library = self.library_fixture()
        report = self.run_preflight(library_targets=["Helper=lib/*"],
                                    library_target_jsons={"Helper": library})
        self.assertEqual(report["status"], "needs_link_and_device_review")
        comparison = report["library_source_comparison"]
        self.assertEqual(comparison["unverified_groups"], [])
        self.assertEqual(comparison["checked_groups"][0]["missing_from_library_manifest"], [])
        self.assertEqual(report["app_source_comparison"]["library_targets_requiring_separate_review"], [])

    def test_library_cross_check_mismatch(self):
        library = self.library_fixture()
        self.write("lib/other.cpp")
        library["sources"].append({"path": "lib/other.cpp", "compileGroupIndex": 0})
        report = self.run_preflight(library_targets=["Helper=lib/*"],
                                    library_target_jsons={"Helper": library})
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["library_source_comparison"]["checked_groups"][0]["missing_from_library_manifest"],
                         ["lib/other.cpp"])

    def test_library_unknown_name(self):
        library = self.library_fixture()
        report = self.run_preflight(library_targets=["Helper=lib/*"],
                                    library_target_jsons={"Other": library})
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(report["library_source_comparison"]["unknown_groups"], ["Other"])

    def test_library_missing_generated_header(self):
        library = self.library_fixture()
        library["sources"].append({"path": "lib/generated.h", "isGenerated": True})
        report = self.run_preflight(library_targets=["Helper=lib/*"],
                                    library_target_jsons={"Helper": library})
        self.assertEqual(report["status"], "blocked")

    def test_library_wrong_product_type(self):
        library = self.library_fixture()
        library["type"] = "SHARED_LIBRARY"
        with self.assertRaises(ValueError):
            self.run_preflight(library_targets=["Helper=lib/*"],
                               library_target_jsons={"Helper": library})

    def test_generated_header_available(self):
        self.write("gen/config.h", "#define VALUE 42")
        self.target["sources"].append({"path": "gen/config.h", "isGenerated": True})
        report = self.run_preflight()
        self.assertTrue(report["source_inventory"]["generated_inputs"][0]["available"])

    def test_generated_header_missing(self):
        self.target["sources"].append({"path": "gen/config.h", "isGenerated": True})
        report = self.run_preflight()
        self.assertEqual(report["status"], "blocked")
        self.assertFalse(report["source_inventory"]["generated_inputs"][0]["available"])

    def test_generated_source_in_manifest(self):
        self.write("gen/code.cpp")
        self.entries.append(self.command("gen/code.cpp"))
        self.target["sources"].append({"path": "gen/code.cpp", "isGenerated": True, "compileGroupIndex": 0})
        report = self.run_preflight()
        self.assertEqual(report["status"], "needs_link_and_device_review")
        self.assertTrue(report["source_inventory"]["generated_inputs"][0]["compiled"])

    def test_outside_root_generated(self):
        with tempfile.TemporaryDirectory() as external:
            path = pathlib.Path(external).resolve() / "config.h"
            path.touch()
            self.target["sources"].append({"path": str(path), "isGenerated": True})
            self.assertEqual(self.run_preflight()["status"], "blocked")

    def test_symlink_generated(self):
        self.write("real.h")
        (self.root / "linked.h").symlink_to("real.h")
        self.target["sources"].append({"path": "linked.h", "isGenerated": True})
        self.assertEqual(self.run_preflight()["status"], "blocked")

    def test_source_root_subdirectory(self):
        self.write("src/main.cpp")
        self.entries = [self.command("src/main.cpp")]
        report = self.run_preflight(source_root=self.root / "src")
        self.assertEqual(report["status"], "needs_link_and_device_review")
        self.assertEqual(report["source_inventory"]["compiled_sources"], ["src/main.cpp"])

    def test_invalid_compile_group(self):
        self.target["sources"][0]["compileGroupIndex"] = True
        with self.assertRaises(ValueError):
            self.run_preflight()

    def test_duplicate_compiled_source(self):
        self.target["sources"].append(dict(self.target["sources"][0]))
        self.assertEqual(self.run_preflight()["status"], "blocked")

    def test_excluded_app_source_detected(self):
        self.assertEqual(self.run_preflight(exclude=["main.cpp"])["status"], "blocked")

    def test_cli_no_project_writes(self):
        db = self.write("compile_commands.json", json.dumps(self.entries))
        target = self.write("target.json", json.dumps(self.target))
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.root), str(db), str(target),
                               "--name", "Sample", "--bundle-id", "dev.example.sample"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "needs_link_and_device_review")
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_cli_library_target_json(self):
        library = self.library_fixture()
        db = self.write("compile_commands.json", json.dumps(self.entries))
        target = self.write("target.json", json.dumps(self.target))
        lib_target = self.write("helper-target.json", json.dumps(library))
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.root), str(db), str(target),
                               "--name", "Sample", "--bundle-id", "dev.example.sample",
                               "--library-target", "Helper=lib/*",
                               "--library-target-json", f"Helper={lib_target}"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["library_source_comparison"]["unverified_groups"], [])

    def test_cli_blocked_exit(self):
        self.target["sources"].append({"path": "missing.h", "isGenerated": True})
        db = self.write("compile_commands.json", json.dumps(self.entries))
        target = self.write("target.json", json.dumps(self.target))
        proc = subprocess.run([sys.executable, str(SCRIPT), str(self.root), str(db), str(target),
                               "--name", "Sample", "--bundle-id", "dev.example.sample"],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
