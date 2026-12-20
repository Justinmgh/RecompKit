import filecmp, importlib.util, json, pathlib, subprocess, sys, tempfile, unittest, zipfile, struct

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("prebuilt", ROOT / "scripts/prebuilt-toolchain.py")
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)
KEY = "b" * 64
ARCHIVE = b"!<arch>\n__.SYMDEF SORTED".ljust(60, b" ")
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
            p.write_bytes(ARCHIVE + name.encode() if name.endswith(".a") else name.encode())
        self.toolchain = self.root / "tc"
        cache.stage(source, self.toolchain, KEY)

    def run_tool(self, out, key=KEY, toolchain=None):
        return subprocess.run([sys.executable, str(SCRIPT), str(toolchain or self.toolchain), key, str(out)],
                              capture_output=True, text=True)

    def test_source_only_update_reuses_toolchain_and_preserves_original(self):
        old,new=self.root/'old',self.root/'new'
        self.assertEqual(self.run_tool(old).returncode,0)
        old_manifest=(old/'recompkit.json').read_bytes()
        old_lock=json.loads((old/'selfhost.lock.json').read_text())
        command=[sys.executable,str(ROOT/'scripts/prepare-selfhost-update.py'),str(old),str(new),
                 '--version','0.9.0','--build','11','--bundle-id','dev.recompkit.selfhost11']
        r=subprocess.run(command,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        m=json.loads((new/'recompkit.json').read_text())
        self.assertEqual((m['version'],m['build'],m['bundle_id']),('0.9.0','11','dev.recompkit.selfhost11'))
        new_lock=json.loads((new/'selfhost.lock.json').read_text())
        self.assertEqual(old_lock['toolchain_key'],new_lock['toolchain_key'])
        for name,digest in old_lock['files'].items():
            if name.startswith(('libs/','toolchain/','include/')):
                self.assertEqual(new_lock['files'][name],digest)
                self.assertEqual((old/name).read_bytes(),(new/name).read_bytes())
        self.assertEqual((old/'recompkit.json').read_bytes(),old_manifest)
        self.assertEqual(json.loads((old/'selfhost.lock.json').read_text()),old_lock)
        self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0)
        # Tampering must not be silently re-locked, even though a new export is requested.
        (old/'libs/libioscc.a').write_bytes(b'changed')
        command[3]=str(self.root/'rejected')
        self.assertNotEqual(subprocess.run(command,capture_output=True).returncode,0)
        self.assertFalse((self.root/'rejected').exists())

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

    def test_real_bootstrap_archive_count_and_schema2_boundary(self):
        source = self.root / "source"
        # Run 50592060073 produced libioscc plus 161 LLVM archives.
        for count in (162, 256, 257):
            existing = list((source / cache.LIB).glob("*.a"))
            for i in range(count - 1 - len(existing)):
                (source / cache.LIB / f"libExtra{len(existing)+i:03d}.a").write_bytes(ARCHIVE)
            toolchain = self.root / f"tc-{count}"
            cache.stage(source, toolchain, KEY)
            out = self.root / f"out-{count}"
            r = self.run_tool(out, toolchain=toolchain)
            if count == 257:
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertIn("257 static libraries exceed", r.stderr)
                self.assertFalse(out.exists())
            else:
                self.assertEqual(r.returncode, 0, r.stderr)
                m = json.loads((out / "recompkit.json").read_text())
                self.assertEqual(m["schema"], 2)
                self.assertEqual(len(m["static_libraries"]), count)
                self.assertEqual(m["static_libraries"][0], "libs/libioscc.a")
                self.assertEqual(m["static_libraries"][1:], sorted(m["static_libraries"][1:]))
                self.assertTrue(all((out / lib).is_file() for lib in m["static_libraries"]))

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

    def test_verifier_detects_damage(self):
        out = self.root / "ok"
        self.assertEqual(self.run_tool(out).returncode, 0)
        verify = ROOT / "scripts/verify-selfhost.py"
        run = lambda: subprocess.run([sys.executable, str(verify), str(out)], capture_output=True, text=True)
        self.assertEqual(run().returncode, 0)
        (out / "libs/llvm/libLLVMCore.a").write_bytes(b"not an archive")
        r = run()
        self.assertEqual(r.returncode, 1)
        self.assertIn("hash mismatch", r.stderr)
        self.assertIn("not an indexed archive", r.stderr)
        (out / "extra.txt").write_text("x")
        (out / "link").symlink_to(out / "extra.txt")
        r = run()
        self.assertIn("unlocked file: extra.txt", r.stderr)
        self.assertIn("symlink: link", r.stderr)

    def test_verifier_requires_locked_manifest(self):
        out = self.root / "unlocked"
        self.assertEqual(self.run_tool(out).returncode, 0)
        lock_path = out / "selfhost.lock.json"
        lock = json.loads(lock_path.read_text())
        del lock["files"]["recompkit.json"]
        lock_path.write_text(json.dumps(lock))
        r = subprocess.run([sys.executable, str(ROOT / "scripts/verify-selfhost.py"), str(out)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("unlocked file: recompkit.json", r.stderr)

    def test_non_archive_library_refused_before_publish(self):
        (self.toolchain / "llvm-ios-build/lib/libLLVMCore.a").write_bytes(b"junk")
        out = self.root / "bad"
        self.assertNotEqual(self.run_tool(out).returncode, 0)
        self.assertFalse(out.exists())

    def test_workflow_exports_samples_from_bootstrap_ipa(self):
        ipa = self.root / "fixture.ipa"
        base = "Payload/RecompKit.app/"
        with zipfile.ZipFile(ipa, "w") as z:
            z.writestr(base + "project-library/libs/libfactor.a", ARCHIVE)
            z.writestr(base + "project-framework/Vendor/RKFx.framework/RKFx",
                       struct.pack("<IiiII", 0xFEEDFACF, 0x0100000C, 0, 6, 0) + b"\0" * 32)
            z.writestr(base + "project-framework/Vendor/RKFx.framework/Info.plist", b"fixture")
        out = self.root / "from-ipa"
        args = [sys.executable, str(SCRIPT), str(self.toolchain), KEY]
        r = subprocess.run(args + [str(out), "--samples-ipa", str(ipa)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((out / "samples/project-library/libs/libfactor.a").read_bytes(), ARCHIVE)
        self.assertTrue((out / "samples/project-framework/Vendor/RKFx.framework/RKFx").is_file())
        # Missing and case-only duplicate fixture paths must fail before publication.
        with zipfile.ZipFile(ipa, "a") as z:
            z.writestr(base + "project-library/libs/LIBFACTOR.A", ARCHIVE)
        bad = self.root / "bad-ipa"
        self.assertNotEqual(subprocess.run(args + [str(bad), "--samples-ipa", str(ipa)], capture_output=True).returncode, 0)
        self.assertFalse(bad.exists())
        flow = (ROOT / ".github/workflows/bootstrap-macos.yml").read_text()
        self.assertIn("--samples-ipa dist/RecompKit-0.8.0-build10-bootstrap.ipa", flow)
        self.assertIn("--bootstrap-fixtures", flow)
        preflight = flow.split("  preflight:", 1)[1].split("  bootstrap:", 1)[0]
        self.assertIn("unittest discover", preflight)
        self.assertIn("dist/host-tests.log", preflight)

    def test_samples_export_and_flag_parity_with_package_script(self):
        lib = self.root / "libfactor.a"
        lib.write_bytes(ARCHIVE)
        fw = self.root / "RKFx.framework"
        fw.mkdir()
        (fw / "RKFx").write_bytes(b"x")
        (fw / "Info.plist").write_text("x")
        out = self.root / "with-samples"
        r = subprocess.run([sys.executable, str(SCRIPT), str(self.toolchain), KEY, str(out),
                            "--samples-archive", str(lib), "--samples-framework", str(fw)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((out / "samples/project-framework/recompkit.json").is_file())
        self.assertTrue((out / "samples/project-library/libs/libfactor.a").is_file())
        self.assertNotEqual(subprocess.run([sys.executable, str(SCRIPT), str(self.toolchain), KEY, str(self.root / "x"),
                                            "--samples-archive", str(lib)], capture_output=True).returncode, 0)
        # The app builder and the Linux packager must link the same system frameworks and libraries.
        build = (ROOT / "src/rk_project_build.h").read_text()
        package = (ROOT / "scripts/package-linux.sh").read_text()
        import re
        manifest = json.loads((out / "recompkit.json").read_text())
        for fwk in re.findall(r"-framework (\w+)", package):
            self.assertIn(fwk, manifest["frameworks"])
        for flag in ("-lSystem", "-lobjc", "-lc++"):
            self.assertIn(flag, package)
            self.assertIn('@"%s"' % flag, build)
        # Archive order: objects, then source archives, then prebuilt archives, then frameworks, then -l.
        self.assertLess(build.index("[args addObjectsFromArray:objects]"), build.index("[args addObjectsFromArray:builtLibraries]"))
        self.assertLess(build.index("[args addObjectsFromArray:builtLibraries]"), build.index('@"-framework"'))
        self.assertLess(build.index('@"-framework"'), build.index('@"-lSystem"'))


if __name__ == "__main__":
    unittest.main()
