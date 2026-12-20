import json
import importlib.util
from pathlib import Path
import tempfile
import os
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prebuilt", ROOT / "scripts/prebuilt-toolchain.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)
KEY = "a" * 64


class PrebuiltTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.dest = self.root / "caches" / KEY
        for name in cache.REQUIRED | {cache.LIB+"libLLVMCore.a", cache.HEADERS+"nested/header.h"}:
            p = self.source / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(name.encode())
        self.stage()

    def stage(self):
        cache.stage(self.source, self.dest, KEY)

    def test_bootstrap_cache_hit_skips_compiler_build(self):
        # Synthetic Darwin command wrappers, not a real Apple or LLVM build.
        workspace = self.root / "host"
        scripts = workspace / "scripts"
        scripts.mkdir(parents=True)
        for name in ("bootstrap-macos.sh", "prebuilt-toolchain.py", "adapt_upstream.py", "ios-compiler-pin.txt"):
            shutil.copy(ROOT / "scripts" / name, scripts)
        tools = self.root / "bin"
        tools.mkdir()
        sdk = self.root / "SDK"
        (sdk / "System/Library/Frameworks/UIKit.framework").mkdir(parents=True)
        (sdk / "SDKSettings.json").write_text("{}")
        (sdk / "System/Library/Frameworks/UIKit.framework/UIKit.tbd").touch()
        log = self.root / "calls"
        env = dict(os.environ, PATH=str(tools)+os.pathsep+os.environ["PATH"],
                   FAKE_SDK=str(sdk), FAKE_BIN=str(tools), LOG=str(log),
                   RK_PREBUILT_ROOT=str(self.root / "prebuilt"), RK_FORCE_LLVM="0", RK_SKIP_IPA_VERIFY="1")
        def stub(path, body):
            path.write_text("#!/bin/bash\nset -euo pipefail\n"+body+"\n")
            path.chmod(0o755)
        stub(tools / "uname", 'if [[ "$1" == -s ]]; then echo Darwin; else echo arm64; fi')
        stub(tools / "xcrun", 'case "$*" in "--sdk iphoneos --show-sdk-path") echo "$FAKE_SDK";; "--sdk iphoneos --show-sdk-version") echo 18.5;; "--find clang") echo "$FAKE_BIN/clang";; "--find ld") echo "$FAKE_BIN/ld";; *) exit 88;; esac')
        for tool in ("clang", "cmake", "ninja", "xcodebuild"):
            stub(tools / tool, 'echo fixed-version')
        for tool in ("git", "make"):
            stub(tools / tool, 'echo forbidden >> "$LOG"; exit 91')
        for tool in ("unzip", "file", "codesign"):
            stub(tools / tool, 'exit 0')
        # Override the post-package inspection call as well.
        stub(tools / "xcrun", (tools / "xcrun").read_text().split("set -euo pipefail\n",1)[1].replace('*) exit 88;;', 'vtool*) exit 0;; *) exit 88;;'))
        stub(scripts / "preflight-macos.sh", 'echo preflight >> "$LOG"')
        stub(scripts / "package-linux.sh", 'echo "package $2" >> "$LOG"')
        cmd = ["bash", str(scripts / "bootstrap-macos.sh")]
        identity = subprocess.check_output(cmd+["--identity"], env=env, text=True).strip()
        self.assertRegex(identity, r"^[0-9a-f]{64}$")
        target = Path(env["RK_PREBUILT_ROOT"]) / identity
        cache.stage(self.source, target, identity)
        result = subprocess.run(cmd, env=env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified prebuilt LLVM cache hit", result.stdout)
        self.assertFalse((Path(env["RK_PREBUILT_ROOT"]) / (".rk-staged-" + identity)).exists())
        self.assertEqual(log.read_text().splitlines(), ["preflight", "package "+str(target)])
        (sdk / "SDKSettings.json").write_text('{"changed": true}')
        self.assertNotEqual(subprocess.check_output(cmd+["--identity"], env=env, text=True).strip(), identity)

    def test_workflow_supersedes_corrupt_entries(self):
        flow = (ROOT / ".github/workflows/bootstrap-macos.yml").read_text()
        self.assertIn("restore-keys", flow)
        self.assertIn("github.run_id", flow)
        self.assertIn(".rk-staged-", flow)
        self.assertNotIn("cache-hit != 'true'", flow.split("Save verified prebuilt toolchain")[1][:200])

    def test_roundtrip(self):
        cache.verify(self.dest, KEY)
        self.assertEqual((self.dest / "ioscc.h").read_bytes(), b"ioscc.h")
        self.assertFalse((self.dest / ".git").exists())

    def test_wrong_identity(self):
        with self.assertRaises(ValueError):
            cache.verify(self.dest, "b" * 64)

    def test_modified_file(self):
        (self.dest / "ioscc.h").write_bytes(b"ioscc.X")
        with self.assertRaises(ValueError):
            cache.verify(self.dest, KEY)

    def test_extra_library(self):
        (self.dest / cache.LIB / "extra.a").touch()
        with self.assertRaises(ValueError):
            cache.verify(self.dest, KEY)

    def test_missing_header(self):
        (self.dest / cache.HEADERS / "nested/header.h").unlink()
        with self.assertRaises(ValueError):
            cache.verify(self.dest, KEY)

    def test_symlink_rejected(self):
        p = self.dest / "ioscc.h"
        p.unlink()
        p.symlink_to(self.source / "ioscc.h")
        with self.assertRaises(ValueError):
            cache.verify(self.dest, KEY)

    def test_source_symlink_rejected(self):
        p = self.source / "ioscc.h"
        p.unlink()
        p.symlink_to(self.dest / "ioscc.h")
        with self.assertRaises(ValueError):
            self.stage()

    def test_failed_stage_preserves_existing(self):
        (self.source / "ioscc.h").unlink()
        with self.assertRaises(OSError):
            self.stage()
        cache.verify(self.dest, KEY)

    def test_invalid_cache_quarantined(self):
        (self.dest / "ioscc.h").write_text("bad")
        self.stage()
        cache.verify(self.dest, KEY)
        quarantined = list(self.dest.parent.glob(".rk-invalid-*/toolchain/ioscc.h"))
        self.assertEqual(len(quarantined), 1)
        self.assertEqual(quarantined[0].read_text(), "bad")

    def test_old_quarantines_pruned(self):
        for text in ("bad1", "bad2", "bad3"):
            (self.dest / "ioscc.h").write_text(text)
            self.stage()
        quarantined = list(self.dest.parent.glob(".rk-invalid-*"))
        self.assertEqual(len(quarantined), 1)
        self.assertEqual((quarantined[0] / "toolchain/ioscc.h").read_text(), "bad3")

    def test_boolean_schema_rejected(self):
        path = self.dest / cache.MANIFEST
        data = json.loads(path.read_text())
        data["schema"] = True
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            cache.verify(self.dest, KEY)


if __name__ == "__main__":
    unittest.main()
