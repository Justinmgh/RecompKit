# Build 10 device acceptance (candidate v0.8.0)

Before a bootstrap, run the Linux host checks and standalone Apple preflight. This candidate keeps compiler calls serial. Do not edit resources or sources during a build.

After backing up SDK and Projects, sign/install the new RecompKit IPA. Confirm build 10 in the title and load the existing SDK.

1. Run the compiler self-test (15 stages; signed output 84).
2. Build ResourceExample twice, with unchanged sources and SDK. It has 8 translation units, two source archives and two resource files, totaling 20 bytes (11 + 9). On a clean cache expect 0 hits / 8 misses, then 8 hits / 0 misses. Export the report and journal. The signed app must display 624 and Resources OK.
3. Edit only Assets/sub/message.txt to a different string in the fixture copy. Rebuild: 8/8 object hits; sign/launch should display Resources FAILED. Restore resource text to resource-ok and repeat: Resources OK. This checks that packaging refreshes resource data without invalidating unrelated compiled objects.
4. Use a copy of the project for a negative test: add Info.plist to resources and create that file. The loader must reject the manifest before compiling. Never overwrite the original generated IPA.
5. Remaining device acceptance: isolated target macro/optimization edits, interrupted build recovery, and Storage retention. Keep the existing Build 9 evidence separate.

The host roundtrip verifies resource byte content and ZIP CRC, not iPadOS signing or a real device launch. Resource paths must be printable ASCII in this initial version. Raw resources are copied, not compiled; dynamic frameworks, asset catalog/storyboard/Metal compilation and generation of headers remain outside this milestone. No Apple SDK or third-party game content is distributed.

## Compatibility matrix (Build 10 integration)
| Feature | Host-tested | Apple preflight | Device |
|---|---|---|---|
| Resources | yes | passed (earlier) | pending |
| Embedded frameworks (validator) | yes | dylib step added, not run | pending (needs external re-sign) |
| Generated sources/headers (`prepare-generated.py`) | yes | n/a | n/a |
| Target dependency ordering (converter) | yes | n/a | n/a |
| Self-host project (`prepare-selfhost.py`) | yes (synthetic toolchain) | n/a | pending |
| Prebuilt LLVM reuse | yes | not validated | n/a |
| `file_sharing` plist keys | no (Foundation) | driver cases added, not run | pending |
