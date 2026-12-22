import importlib.util
import pathlib
import tempfile
import unittest
import shutil
import subprocess
import json
import hashlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(filename, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fixture = load("prepare-cmake-fixture.py", "fixture")
preflight = load("preflight-cmake-project.py", "fixture_preflight")


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name).resolve() / "project"
        self.summary = fixture.prepare(self.root)

    def test_inventory_and_determinism(self):
        self.assertEqual(self.summary, {"sources": 99, "archives": 3,
                                        "expected": 1904, "header_edit_expected": 1936})
        manifest = json.loads((self.root / "recompkit.json").read_text())
        paths = manifest["sources"] + [p for target in manifest["library_targets"] for p in target["sources"]]
        self.assertEqual(len(set(paths)), 99)
        self.assertTrue(all((self.root / p).is_file() for p in paths))
        other = self.root.parent / "other"
        fixture.prepare(other)
        self.assertEqual({p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()},
                         {p.relative_to(other): p.read_bytes() for p in other.rglob("*") if p.is_file()})

    def test_existing_directory_unchanged(self):
        manifest = self.root / "recompkit.json"
        before = manifest.read_bytes()
        with self.assertRaises(ValueError):
            fixture.prepare(self.root)
        self.assertEqual(manifest.read_bytes(), before)

    def test_existing_generated_tool_reproduces_header(self):
        generated = load("prepare-generated.py", "fixture_generated")
        path = self.root / "generated/factor.h"
        before = path.read_bytes()
        spec_path = self.root / "generated-spec.json"
        current = generated.prepare(self.root, spec_path, check=True)
        self.assertEqual(current["generated/factor.h"], hashlib.sha256(before).hexdigest())
        generated.prepare(self.root, spec_path)
        self.assertEqual(path.read_bytes(), before)
        spec = json.loads(spec_path.read_text())
        spec["outputs"][0]["vars"]["RK_FACTOR"] = "8"
        spec_path.write_text(json.dumps(spec))
        generated.prepare(self.root, spec_path)
        self.assertEqual(path.read_text(), "#pragma once\n#define RK_FACTOR 8\n")

    def test_preflight_and_converter_roundtrip(self):
        # Synthetic iOS records from the declared fixture; not CMake output.
        manifest = fixture.manifest()
        entries = []
        app = {"type": "EXECUTABLE", "name": fixture.NAME, "compileGroups": [{"language": "CXX"}, {"language": "OBJCXX"}],
               "sources": [{"path": p, "compileGroupIndex": int(p.endswith(".mm"))} for p in manifest["sources"]],
               "link": {"language": "CXX", "commandFragments": [{"fragment": "libEngine.a libMath.a libData.a -framework UIKit -framework Foundation", "role": "libraries"}]}}
        groups = {}
        for group in [{"name": "App", "sources": manifest["sources"]}, *manifest["library_targets"]]:
            for path in group["sources"]:
                args = ["clang++", "-c", path, "-std=c++20", "-O" + group.get("optimization", "1"), "-Iinclude", "-Igenerated"]
                if path.endswith(".mm"):
                    args.append("-fobjc-arc")
                args += ["-D" + key + "=" + value for key, value in group.get("defines", {}).items()]
                entries.append({"file": path, "directory": str(self.root), "arguments": args})
            if group["name"] != "App":
                groups[group["name"]] = {"type": "STATIC_LIBRARY", "name": group["name"],
                    "compileGroups": [{"language": "CXX"}], "sources": [
                        {"path": p, "compileGroupIndex": 0} for p in group["sources"]]}
        groups["Math"]["sources"].append({"path": "generated/factor.h", "isGenerated": True})
        options = dict(name=fixture.NAME, bundle_id=fixture.BUNDLE_ID,
                       frameworks=["UIKit", "Foundation"], libraries=[],
                       library_targets=["Math=math/*", "Data=data/*", "Engine=engine/*"],
                       target_deps=["Engine=Math,Data"], per_target_settings=True, resources=["Assets"])
        report = preflight.preflight(self.root, entries, app, library_target_jsons=groups, **options)
        self.assertEqual(report["status"], "needs_link_and_device_review", report)
        self.assertEqual(report["compile"]["supported_commands"], 99)
        self.assertEqual(len(report["library_source_comparison"]["checked_groups"]), 3)
        self.assertFalse(report["library_source_comparison"]["unverified_groups"])
        converted = preflight.compiler.convert(self.root, entries, **options)
        self.assertEqual(converted, {**manifest, "static_libraries": []})

    @unittest.skipUnless(shutil.which("g++") and shutil.which("ar"), "GCC and ar unavailable")
    def test_native_archives_and_incremental_header(self):
        # Actual host compilation and archive link. Never invokes an iOS SDK.
        out = self.root.parent / "objects"
        out.mkdir()
        objects = {}
        groups = fixture.manifest()["library_targets"]
        def run(*args):
            return subprocess.run(args, cwd=self.root, check=True, capture_output=True, text=True)
        def compile_one(path, group):
            obj = out / (path.replace("/", "_") + ".o")
            args = ["g++", "-std=c++20", "-O" + group.get("optimization", "1"),
                    "-Iinclude", "-Igenerated"]
            args += ["-D" + k + "=" + v for k,v in group.get("defines", {}).items()]
            run(*args, "-c", path, "-o", str(obj))
            objects[path] = obj
        def archive(group):
            target = out / (group["name"] + ".a")
            run("ar", "rcs", str(target), *(str(objects[p]) for p in group["sources"]))
            return target
        def link(archives):
            exe = out / "fixture"
            run("g++", str(objects["app/check.cpp"]), str(objects["host/main.cpp"]),
                *map(str, archives), "-o", str(exe))
            return run(str(exe)).stdout.strip()
        for group in groups:
            for path in group["sources"]:
                compile_one(path, group)
        for path in ("app/check.cpp", "host/main.cpp"):
            compile_one(path, {})
        archives = [archive(group) for group in groups]
        self.assertEqual(link(archives), "1904")
        # Confirm actual GCC preprocessor impact from changing only the generated header.
        def digest_preprocessed(path, group):
            args = ["g++", "-std=c++20", "-Iinclude", "-Igenerated", "-E", path]
            args += ["-D" + k + "=" + v for k,v in group.get("defines", {}).items()]
            return hashlib.sha256(run(*args).stdout.encode()).hexdigest()
        before = {p: digest_preprocessed(p, g) for g in groups for p in g["sources"]}
        before.update({p: digest_preprocessed(p, {}) for p in ("app/check.cpp", "host/main.cpp")})
        (self.root / "generated/factor.h").write_text("#pragma once\n#define RK_FACTOR 8\n")
        changed = {p for g in groups for p in g["sources"] if digest_preprocessed(p, g) != before[p]}
        changed.update(p for p in ("app/check.cpp", "host/main.cpp") if digest_preprocessed(p, {}) != before[p])
        self.assertEqual(changed, set(fixture.sources("Math")))
        math = next(g for g in groups if g["name"] == "Math")
        for path in math["sources"]:
            compile_one(path, math)
        archive(math)
        self.assertEqual(link(archives), "1936")


if __name__ == "__main__":
    unittest.main()
