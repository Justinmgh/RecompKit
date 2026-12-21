import importlib.util
import json
import pathlib
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("portable_export", ROOT / "scripts/export-portable-project.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def ar_member(name, data):
    header = (name.ljust(16) + "0".ljust(12) + "0".ljust(6) + "0".ljust(6)
              + "644".ljust(8) + str(len(data)).ljust(10) + "`\n").encode()
    return header + data + (b"\n" if len(data) % 2 else b"")


def synthetic_archive(platform=2, indexed=True, cpu=0x100000c):
    # Structurally valid parser fixture only: not a linkable library.
    obj = struct.pack("<8I", 0xfeedfacf, cpu, 0, 1, 1, 24, 0, 0)
    obj += struct.pack("<6I", 0x32, 24, platform, 0x100000, 0x120000, 0)
    return b"!<arch>\n" + (ar_member("/", b"\x00" * 4) if indexed else b"") + ar_member("demo.o/", obj)


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name).resolve()
        self.root = self.base / "source"
        self.root.mkdir()
        self.destination = self.base / "portable"
        self.manifest = {"schema": 2, "name": "Sample", "bundle_id": "dev.example.sample",
                         "sources": ["app/main.cpp"], "include_dirs": ["include"],
                         "library_targets": [{"name": "Core", "sources": ["lib/core.cpp"],
                                              "include_dirs": ["generated"]}],
                         "resources": ["Assets"], "frameworks": ["UIKit"]}
        self.write("app/main.cpp", '#include "common.h"\n')
        self.write("lib/core.cpp", '#include "config.h"\n')
        self.write("include/common.h", "#pragma once\n")
        self.write("generated/config.h", "#define VALUE 7\n")
        self.write("Assets/message.txt", "hello\n")
        self.write("LICENSE", "Original test fixture\n")
        self.write("notes.txt", "not selected\n")
        self.write_manifest()

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def write_manifest(self):
        self.write("recompkit.json", json.dumps(self.manifest))

    def test_plan_and_export_verify(self):
        _, plan = tool.plan(self.root, extra=["LICENSE"])
        self.assertEqual(plan["source_count"], 2)
        self.assertIn("generated/config.h", plan["files"])
        self.assertNotIn("notes.txt", plan["files"])
        lock = tool.export(self.root, self.destination, extra=["LICENSE"])
        self.assertEqual(tool.verify(self.destination)["status"], "verified_contents")
        self.assertEqual(lock["files"]["LICENSE"]["bytes"], len("Original test fixture\n"))
        self.assertFalse((self.destination / "notes.txt").exists())

    def test_source_untouched(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        tool.plan(self.root)
        tool.export(self.root, self.destination)
        after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_real_fixture_roundtrip(self):
        spec = importlib.util.spec_from_file_location("portable_fixture", ROOT / "scripts/prepare-cmake-fixture.py")
        fixture = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture)
        original = self.base / "multi-target"
        fixture.prepare(original)
        lock = tool.export(original, self.destination, generated_spec="generated-spec.json")
        self.assertEqual(lock["source_count"], 99)
        self.assertEqual(len(lock["files"]), 106)
        self.assertEqual(tool.verify(self.destination)["status"], "verified_contents")
        self.assertFalse((self.destination / "host/main.cpp").exists())
        self.assertFalse((self.destination / "CMakeLists.txt").exists())

    def test_existing_destination(self):
        self.destination.mkdir()
        marker = self.destination / "marker"
        marker.write_text("keep")
        with self.assertRaises(ValueError):
            tool.export(self.root, self.destination)
        self.assertEqual(marker.read_text(), "keep")

    def test_nested_destination(self):
        with self.assertRaises(ValueError):
            tool.export(self.root, self.root / "output")

    def test_missing_source(self):
        (self.root / "app/main.cpp").unlink()
        with self.assertRaises(OSError):
            tool.plan(self.root)

    def test_traversal_and_private_paths(self):
        for path in ("../escape", "/absolute", "include/../app/main.cpp",
                     ".git/config", "private.p12", "SDK/iPhoneOS.sdk/usr"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                tool.plan(self.root, extra=[path])

    def test_symlink(self):
        (self.root / "include/link.h").symlink_to(self.root / "generated/config.h")
        with self.assertRaises(ValueError):
            tool.plan(self.root)

    def test_case_collision(self):
        self.write("include/COMMON.h", "other")
        with self.assertRaises(ValueError):
            tool.plan(self.root)

    def test_unexpected_file_or_empty_directory(self):
        tool.export(self.root, self.destination)
        extra = self.destination / "extra"
        extra.mkdir()
        with self.assertRaises(ValueError):
            tool.verify(self.destination)
        extra.rmdir()
        (self.destination / "extra.txt").write_text("extra")
        with self.assertRaises(ValueError):
            tool.verify(self.destination)

    def test_same_size_content_tamper(self):
        tool.export(self.root, self.destination)
        (self.destination / "Assets/message.txt").write_text("other\n")
        with self.assertRaisesRegex(ValueError, "hash or size"):
            tool.verify(self.destination)

    def test_empty_include_directory(self):
        (self.root / "include/common.h").unlink()
        tool.export(self.root, self.destination)
        self.assertTrue((self.destination / "include").is_dir())
        self.assertEqual(tool.verify(self.destination)["status"], "verified_contents")

    def test_lock_covers_manifest(self):
        tool.export(self.root, self.destination)
        manifest_path = self.destination / "recompkit.json"
        manifest_path.write_text(manifest_path.read_text().replace("Sample", "Tamper"))
        with self.assertRaises(ValueError):
            tool.verify(self.destination)

    def test_generated_spec_freshness_and_dependencies(self):
        self.write("templates/config.h.in", "#define VALUE @N@\n")
        self.write("spec.json", json.dumps({"schema": 1, "outputs": [
            {"path": "generated/config.h", "op": "configure", "from": "templates/config.h.in", "vars": {"N": "7"}}
        ]}))
        lock = tool.export(self.root, self.destination, generated_spec="spec.json")
        self.assertIn("spec.json", lock["files"])
        self.assertIn("templates/config.h.in", lock["files"])
        self.assertIn("generated/config.h", lock["generated_hashes"])
        self.assertEqual(tool.verify(self.destination)["status"], "verified_contents")
        self.write("generated/config.h", "#define VALUE 8\n")
        with self.assertRaisesRegex(ValueError, "stale generated"):
            tool.plan(self.root, generated_spec="spec.json")

    def test_archive_requires_checker_for_export(self):
        self.write("libs/demo.a", synthetic_archive())
        self.manifest["static_libraries"] = ["libs/demo.a"]
        self.write_manifest()
        _, plan = tool.plan(self.root)
        self.assertIsNone(plan["archives"]["libs/demo.a"])
        with self.assertRaisesRegex(ValueError, "archive-checker"):
            tool.export(self.root, self.destination)
        self.assertFalse(self.destination.exists())

    @unittest.skipUnless(shutil.which("cc"), "C compiler unavailable")
    def test_native_archive_validation_and_revalidation(self):
        checker = self.base / "checker"
        subprocess.run(["cc", "-std=c17", "-I" + str(ROOT / "src"),
                        str(ROOT / "scripts/check-rk-archive.c"), str(ROOT / "src/rk_archive.c"),
                        "-o", str(checker)], check=True, capture_output=True)
        path = self.write("libs/demo.a", synthetic_archive())
        self.manifest["static_libraries"] = ["libs/demo.a"]
        self.write_manifest()
        lock = tool.export(self.root, self.destination, checker=checker)
        self.assertEqual(lock["archives"], {"libs/demo.a": 1})
        self.assertEqual(tool.verify(self.destination, checker=checker)["archive_revalidation"], "performed")
        self.assertEqual(tool.verify(self.destination)["archive_revalidation"], "not_performed")
        for blob in (synthetic_archive(platform=7), synthetic_archive(cpu=0x1000007),
                     synthetic_archive(indexed=False), b"corrupt"):
            with self.subTest(blob=blob[:16]):
                path.write_bytes(blob)
                with self.assertRaisesRegex(ValueError, "archive rejected"):
                    tool.plan(self.root, checker=checker)
        # A normal host C archive is not an iOS ARM64 archive.
        if shutil.which("ar"):
            source = self.write("host.c", "int sample(void) { return 1; }")
            subprocess.run(["cc", "-c", str(source), "-o", str(self.base / "host.o")], check=True, capture_output=True)
            path.unlink()
            subprocess.run(["ar", "rcs", str(path), str(self.base / "host.o")], check=True, capture_output=True)
            # On arm64 macOS this still must fail because platform != iOS.
            with self.assertRaisesRegex(ValueError, "archive rejected"):
                tool.plan(self.root, checker=checker)


if __name__ == "__main__":
    unittest.main()
