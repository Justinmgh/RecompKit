# Build 10 device acceptance (candidate v0.8.0)

Before a bootstrap, run the Linux host checks and standalone Apple preflight. This candidate keeps compiler calls serial. Do not edit resources or sources during a build.

After backing up SDK and Projects, sign/install the new RecompKit IPA. Confirm build 10 in the title and load the existing SDK.

1. Run the compiler self-test (15 stages; signed output 84).
2. Build ResourceExample twice, with unchanged sources and SDK. It has 8 translation units, two source archives and two resource files, totaling 20 bytes (11 + 9). On a clean cache expect 0 hits / 8 misses, then 8 hits / 0 misses. Export the report and journal. The signed app must display 624 and Resources OK.
3. Edit only Assets/sub/message.txt to a different string in the fixture copy. Rebuild: 8/8 object hits; sign/launch should display Resources FAILED. Restore resource text to resource-ok and repeat: Resources OK. This checks that packaging refreshes resource data without invalidating unrelated compiled objects.
4. Use a copy of the project for a negative test: add Info.plist to resources and create that file. The loader must reject the manifest before compiling. Never overwrite the original generated IPA.
5. Remaining device acceptance: isolated target macro/optimization edits, interrupted build recovery, and Storage retention. Keep the existing Build 9 evidence separate.

The host roundtrip verifies resource byte content and ZIP CRC, not iPadOS signing or a real device launch. Resource paths must be printable ASCII in this initial version. Raw resources are copied, not compiled; asset catalog/storyboard/Metal compilation remain unsupported. Embedded frameworks and host-side generated sources are implemented but require acceptance below. No Apple SDK or third-party game content is distributed.

## FrameworkExample and self-host acceptance
6. Build FrameworkExample from Projects. Expected 8 source objects (4 app, 4 archive), two source archives, one RKFx framework, two app resource files and 20 resource bytes. The first run with a clean cache has 8 misses; the unchanged second run has 8 hits. Sign the app and nested framework using the existing signing method, then verify the app displays **876** and **Resources OK**. The host fixture verifies the arithmetic only; actual dyld loading still needs this test.
7. Change only `shared/common.h` (RK_COMMON 3 to 4), rebuild, and verify 4 archive objects miss and 4 app objects hit; signed output should be 924. Restore the header. Change only the text resource: all eight objects hit, the packaged resource changes, and the app reports Resources FAILED. Restore the resource.
8. Download the optional `RecompKit-0.8.0-build10-selfhost-project` artifact (select export_selfhost with bootstrap). Extract into a fresh `Projects/SelfHostProject` folder, preserving the manifest at its root. Keep the known-good builder and SDK backed up. Build the project and export its log, report and journal. Sign the resulting IPA under its separate bundle ID and install alongside the original where supported by the signing method. Import the authorized SDK into the new app, run the compiler self-test, and build Example. Successful link alone is not self-host acceptance.

## Compatibility matrix (Build 10 integration)
| Feature | Host-tested | Apple preflight | Device |
|---|---|---|---|
| Resources | yes | passed | numeric result 624 confirmed; resource status/edit tests pending |
| Embedded frameworks (validator) | yes | Apple dylib link/rpath passed | numeric result 876 confirmed; full diagnostics pending |
| Generated sources/headers (`prepare-generated.py`) | yes | n/a | n/a |
| Target dependency ordering (converter) | yes | n/a | n/a |
| Self-host project (`prepare-selfhost.py`) | yes | real export passed | self-host loop passed |
| Prebuilt LLVM reuse | yes | cache hit verified | n/a |
| `file_sharing` plist keys | no (Foundation) | loader cases passed | self-built compiler installed; plist not independently inspected |

Apple preflight [run 50585941693](https://github.com/Justinmgh/RecompKit/actions/runs/50585941693), code commit `16c0677`, passed the Foundation, C17, Apple archive and Apple dylib/link/rpath checks. That earlier preflight alone did not test embedded LLVM, packaging, real export or device execution; see the later acceptance update.


## Acceptance update (2026-12-20)
The corrected bootstrap and export passed on macOS in run 50593306230. The tester confirmed all three numerical outputs (84, 624, 876). Warm RecompKit self-build passed all 21 stages; the separately installed self-built compiler produced RKExample with 4 cache misses and all 12 stages passing, and the tester confirmed the installed signed result 84. See VALIDATION.md for evidence boundaries. Cold self-build measurements, resource edit/invalidation and broader compatibility remain separate tests.
