# Self-hosting RecompKit on iPadOS (Build 10 preparation)

**Status: prepared, not verified.** Host tooling is tested on Linux; the Foundation loader/build changes, the Apple preflight additions and the actual on-device self-build have **not** been run.

## Workflow
1. On macOS (GitHub Actions or local `bootstrap-macos.sh`) build/restore the verified prebuilt toolchain (`scripts/prebuilt-toolchain.py stage`, identity key from `bootstrap-macos.sh --identity`).
2. `python3 scripts/prepare-selfhost.py <toolchain-dir> <identity-key> <new-project-dir>` verifies the toolchain (identity, inventory, SHA-256, no symlinks) and writes a portable project: `src/`, `include/ioscc.h`, `libs/libioscc.a`, `libs/llvm/*.a`, `toolchain/lib/clang/22/include` (bundle resource), licenses, `fixtures`, `project-example`, `recompkit.json` (schema 2) and `selfhost.lock.json` (SHA-256 per file). Output is deterministic and never overwrites an existing directory.
3. Copy the directory to Files > On My iPad > RecompKit > Projects and build it with RecompKit. Bundle ID is `dev.recompkit.selfhost` (`dev.recompkit.builder` is reserved by the loader).

## What the manifest reproduces from `package-linux.sh`
Same sources, frameworks, link inputs (libioscc first, then LLVM archives), bundle layout (`toolchain/`, `fixtures/`, `project-example/`, licenses) and, via the new schema 2 key `file_sharing: true`, the `UIFileSharingEnabled` / `LSSupportsOpeningDocumentsInPlace` Info.plist keys. Not reproduced: `prepare-examples.py` sample projects (library/stress/framework fixtures) and the exact orientation/launch plist extras.

## Remaining blockers (all unverified)
1. Device build of the 2048-limit-safe source set with the embedded compiler (`-std=c17` for C, `-O1`), including a ~100–500 MB static link input set and memory pressure on 12 GB RAM.
2. Whether embedded `ld64.lld` honors `-rpath` and accepts a dylib as direct input (the Apple preflight now checks Apple's linker only).
3. External signing: IPA output is ad-hoc/unsigned; installer must re-sign the app and every embedded framework.
4. The prebuilt LLVM cache has not been validated on macOS/Actions, and a bad cache entry under an existing key cannot be replaced (bump `rk-prebuilt-v1`).
5. Generated Info.plist cannot yet express non-default keys beyond `file_sharing`.

## Generated sources/headers
`scripts/prepare-generated.py <project> <spec.json> [--check] [--force]` produces generated headers/sources deterministically (ops `write`, `copy`, `configure` with `@VAR@`/`#cmakedefine`), confined to the project, no symlinks, atomic writes, `generated.lock.json` with SHA-256, never overwriting hand-written files without `--force`, nothing executed. Run it before the build/audit; list outputs in `sources`/`include_dirs` as usual.

## Library link order
`manifest-from-compdb.py --target-deps NAME=DEP[,DEP]` orders archive targets dependents-first and rejects unknown names, self-dependencies and cycles. The builder itself does not interpret dependencies; order is the emitted `library_targets` order.
