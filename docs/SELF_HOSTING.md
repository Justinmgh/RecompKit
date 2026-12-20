# Self-hosting RecompKit on iPadOS (Build 10 preparation)

**Status: self-hosting accepted on the tested iPad (2026-12-20).** The complete [bootstrap workflow](https://github.com/Justinmgh/RecompKit/actions/runs/50593306230) at commit `57421fa` passed (166 macOS tests discovered, 6 skipped, verified LLVM cache hit, successful IPA and self-host export of 8 sources and 162 archives). The user then reported a successful on-device warm self-build, separately installed the self-built app, built a four-language example with four object-cache misses and confirmed the signed app displayed 84. This is a demonstrated self-hosting loop for RecompKit and the tested example; it is not evidence that arbitrary CMake projects build on-device or that a cold self-build was timed. Full original device reports/IPA hashes and peak memory were not supplied.

## Workflow
For GitHub Actions, dispatch the bootstrap workflow with `export_selfhost: true`.
It prepares the project from the same verified cache after the normal IPA upload,
extracts only the known fixture inputs from the newly built bootstrap IPA, validates exported static archives and the fixture framework with the actual RecompKit C parsers, and uploads
a separate seven-day artifact without bundling an SDK. This requires a successful
bootstrap; the complete workflow has now succeeded on macOS. Use the existing IPA artifact
if the optional export fails; inspect the export log before retrying.

1. On macOS (GitHub Actions or local `bootstrap-macos.sh`) build/restore the verified prebuilt toolchain (`scripts/prebuilt-toolchain.py stage`, identity key from `bootstrap-macos.sh --identity`).
2. `python3 scripts/prepare-selfhost.py <toolchain-dir> <identity-key> <new-project-dir>` verifies the toolchain (identity, inventory, SHA-256, no symlinks) and writes a portable project: `src/`, `include/ioscc.h`, `libs/libioscc.a`, `libs/llvm/*.a`, `toolchain/lib/clang/22/include` (bundle resource), licenses, `fixtures`, `project-example`, `recompkit.json` (schema 2) and `selfhost.lock.json` (SHA-256 per file). Output is deterministic and never overwrites an existing directory.
3. Copy the directory to Files > On My iPad > RecompKit > Projects and build it with RecompKit. Bundle ID is `dev.recompkit.selfhost` (`dev.recompkit.builder` is reserved by the loader).

## What the manifest reproduces from `package-linux.sh`
Same sources, frameworks, link inputs (libioscc first, then LLVM archives), bundle layout (`toolchain/`, `fixtures/`, `project-example/`, licenses) and, via the new schema 2 key `file_sharing: true`, the `UIFileSharingEnabled` / `LSSupportsOpeningDocumentsInPlace` Info.plist keys. The builder also emits its standard orientation and launch plist entries. The optional samples are exported in `samples/project-*` as separate projects (not embedded again in the self-built app). The self-hosted application retains the base Example.

## Remaining validation and limitations
1. The tested self-build (8 sources, 162 archives) passed with cached objects and real linking. Cold self-build timing, peak memory and larger real application workloads remain unverified.
2. The tester confirmed FrameworkExample output 876; retain the full report and verify resource status and signed launch explicitly in future runs. The Apple preflight tests Apple's linker independently.
3. External signing: IPA output is ad-hoc/unsigned; installer must re-sign the app and every embedded framework.
4. The prebuilt LLVM cache was verified and reused successfully in run 50593306230. Newly verified rebuilds are saved under fresh keys.
5. There is no general arbitrary Info.plist override; the builder emits its standard keys and optional file sharing.

## Generated sources/headers
`scripts/prepare-generated.py <project> <spec.json> [--check] [--force]` produces generated headers/sources deterministically (ops `write`, `copy`, `configure` with `@VAR@`/`#cmakedefine`), confined to the project, no symlinks, atomic writes, `generated.lock.json` with SHA-256, never overwriting hand-written files without `--force`, nothing executed. Run it before the build/audit; list outputs in `sources`/`include_dirs` as usual.

## Library link order
`manifest-from-compdb.py --target-deps NAME=DEP[,DEP]` orders archive targets dependents-first and rejects unknown names, self-dependencies and cycles. The builder itself does not interpret dependencies; order is the emitted `library_targets` order.

## Build 10 verification additions (host-tested; device steps pending)
- `prepare-selfhost.py` now runs `verify-selfhost.py` (lock hashes, no symlinks, manifest references, indexed archives, libioscc first, licenses, resource headers, `file_sharing`) before publishing. `--samples-archive/--samples-framework` also exports the sample projects to `samples/` (copy individual `samples/project-*` folders into Projects).
- Link order: builder passes objects, source archives, prebuilt archives (libioscc, then LLVM, alphabetical), embedded framework binaries, `-rpath`, `-framework`s, `-lSystem -lobjc -lc++`. Mach-O linkers resolve archives order-independently, so no dependency-driven LLVM ordering is required; a test pins the order and the framework/library set against `package-linux.sh`. Difference: the packager uses `-dead_strip`, the on-device builder does not (larger binary, same behavior). **Not verified with ld64.lld on device.**
- `verify-ipa.py` (run by `bootstrap-macos.sh`) checks single .app, safe names, thin arm64 executable, framework dylibs, resources, self-host content and Files keys. It does not verify signatures.
- Build report `resource_diagnostics` (physical memory, `os_proc_available_memory`, free storage, total link-input bytes, thermal/low-power); measured immediately before linking, including objects, archives and embedded dylibs on the actual link-output volume. The build refuses to start linking with <256 MiB free (exit 11) and warns with >512 MiB inputs or <1 GiB free. `package_resource_diagnostics` independently estimates uncompressed IPA bytes and checks the IPA output volume (exit 11 if insufficient). These are advisory measurements, not guarantees against jetsam or storage races.
- Prebuilt cache recovery: the workflow never exact-hits; restore uses the newest `rk-prebuilt-v1-<identity>-*` entry, and a new entry is saved only when `bootstrap-macos.sh` restaged (marker `.rk-staged-<identity>`), so a corrupt entry is superseded and does not force repeated LLVM rebuilds.

## Device acceptance (self-host)
1. Build `samples/project-framework`; expect resources OK, framework embedded, unsigned IPA; re-sign app + `Frameworks/RKFx.framework` externally and launch. Edit `shared/common.h`: only dependent objects miss.
2. Check the report's `resource_diagnostics`; note peak footprint during a large link.
3. Build the exported self-host project; record time, peak memory, free storage, IPA size; run `verify-ipa.py --selfhost` on the exported IPA; re-sign, install as `dev.recompkit.selfhost`, run the compiler self-test.

The cheap manual macOS preflight now runs the complete host regression suite before Apple SDK checks and uploads both logs; it does not build LLVM. For a manually prepared export use `--samples-ipa dist/RecompKit-0.8.0-build10-bootstrap.ipa` (mutually exclusive with the explicit sample inputs). The bootstrap fixture payload is checked before cache save and export. Static IPA checks are not signatures or device launch verification.

### Actual bootstrap inventory
Run 50592060073 successfully created and verified the bootstrap IPA and saved the prebuilt LLVM cache, but self-host export rejected 162 libraries against the old cap of 128. Schema 2 now permits up to 256 while schema 1 stays at 128. The export validates its actual manifest with the Foundation loader before upload. The compiler cache identity is unchanged by this fix. The corrected export was accepted in run 50593306230 and the user confirmed the self-built app produced a working example IPA on the iPad.
