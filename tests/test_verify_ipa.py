import importlib.util, pathlib, plistlib, struct, tempfile, unittest, zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("vi", ROOT / "scripts/verify-ipa.py")
vi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vi)


def macho(filetype):
    return struct.pack("<IiiII", 0xFEEDFACF, 0x0100000C, 0, filetype, 0) + b"\0" * 32


PLIST = dict(CFBundleExecutable="App", MinimumOSVersion="16.0", CFBundleSupportedPlatforms=["iPhoneOS"], UIFileSharingEnabled=True, LSSupportsOpeningDocumentsInPlace=True,
             UIDeviceFamily=[1, 2], UILaunchScreen={}, UISupportedInterfaceOrientations__ipad=[])
PLIST["UISupportedInterfaceOrientations~ipad"] = PLIST.pop("UISupportedInterfaceOrientations__ipad")


class IPATests(unittest.TestCase):
    def build(self, entries):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = pathlib.Path(d.name) / "t.ipa"
        base = {"Payload/App.app/Info.plist": plistlib.dumps(PLIST), "Payload/App.app/App": macho(2)}
        base.update(entries)
        with zipfile.ZipFile(path, "w") as z:
            for k, v in base.items():
                if v is not None:
                    z.writestr(k, v)
        return path

    def test_valid_with_framework_resources_selfhost(self):
        p = self.build({"Payload/App.app/Frameworks/Fx.framework/Fx": macho(6), "Payload/App.app/Frameworks/Fx.framework/Info.plist": b"x",
                        "Payload/App.app/Assets/a.txt": b"a", "Payload/App.app/LICENSE-LLVM.txt": b"l",
                        "Payload/App.app/LICENSE-ios-compiler.txt": b"l", "Payload/App.app/LICENSE-RecompKit.txt": b"l",
                        "Payload/App.app/toolchain/lib/clang/22/include/arm_neon.h": b"h"})
        self.assertEqual(vi.verify(p, ["Fx"], ["Assets"], True), [])

    def test_bootstrap_fixture_payload(self):
        names = ("fixtures/main.m", "project-example/recompkit.json",
                 "project-resources/recompkit.json", "project-resources/Assets/sub/message.txt",
                 "project-framework/recompkit.json", "project-library/libs/libfactor.a",
                 "project-framework/Vendor/RKFx.framework/Info.plist")
        entries = {"Payload/App.app/" + n: b"x" for n in names}
        dylib = "Payload/App.app/project-framework/Vendor/RKFx.framework/RKFx"
        entries[dylib] = macho(6)
        self.assertEqual(vi.verify(self.build(entries), bootstrap_fixtures=True), [])
        entries[dylib] = macho(2)
        self.assertTrue(vi.verify(self.build(entries), bootstrap_fixtures=True))

    def test_rejections(self):
        self.assertTrue(vi.verify(self.build({"Payload/App.app/App": macho(6)})))
        self.assertTrue(vi.verify(self.build({"Payload/App.app/App": b"junk" * 20})))
        self.assertTrue(vi.verify(self.build({"Payload/App.app/App": None})))
        self.assertTrue(vi.verify(self.build({"Payload/App.app/../evil": b"x"})))
        self.assertTrue(vi.verify(self.build({"Payload/Other.app/x": b"x"})))
        self.assertTrue(vi.verify(self.build({}), ["Fx"]))
        self.assertTrue(vi.verify(self.build({}), [], ["Assets"]))
        self.assertTrue(vi.verify(self.build({}), [], [], True))
        fw = {"Payload/App.app/Frameworks/Fx.framework/Fx": macho(2), "Payload/App.app/Frameworks/Fx.framework/Info.plist": b"x"}
        self.assertTrue(vi.verify(self.build(fw), ["Fx"]))
        fw["Payload/App.app/Frameworks/Fx.framework/Fx"] = macho(6)
        fw["Payload/App.app/Frameworks/Fx.framework/_CodeSignature/CodeResources"] = b"x"
        self.assertTrue(vi.verify(self.build(fw), ["Fx"]))


if __name__ == "__main__":
    unittest.main()
