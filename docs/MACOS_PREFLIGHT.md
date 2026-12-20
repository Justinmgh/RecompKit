# Apple preflight without an embedded LLVM build

On a Mac with a selected full Xcode installation, execute:

```sh
bash scripts/preflight-macos.sh
```

This checks SDK import, Foundation project manifest/cache/retention code, real Apple compiler language modes, portable archive writer output and Apple device linker smoke tests, then iPadOS application and C-source syntax. It uses the installed Apple SDK only. It fetches the pinned ios-compiler commit shallowly to read the public API header, with no checkout or submodule fetch. No LLVM/bootstrap script runs. The shared pin file is also used by the full Linux and macOS bootstrap paths.

An existing upstream Git clone with the pinned commit can be supplied as an argument to avoid any fetch:

```sh
bash scripts/preflight-macos.sh /path/to/ios-compiler
```

The header is read from the pinned Git object rather than from the clone's working tree. Temporary files are cleaned on exit. The full macOS bootstrap calls the same preflight with its existing clone and stops if any check fails.

## Cloud runners (manual only)

- GitHub Actions: use **RecompKit bootstrap (manual)**, select the integrated branch and choose the **preflight** mode (the default after the workflow update is available). Only the preflight job runs; it has a 15-minute timeout and publishes `preflight.log`. Choose **bootstrap** explicitly to build LLVM and an IPA as before.
- Codemagic: choose the separate **RecompKit Apple preflight (no LLVM build)** workflow on the integrated branch. It has a 15-minute maximum, publishes `dist/preflight.log` and does not install cmake, ninja or ccache.

Neither mode is executed automatically by a push or pull request. Confirm the selected ref includes all pending integration fixes before running it; a preflight on an incomplete stacked PR is expected to fail. The timeout is a limit, not a measured runtime or cost estimate. A green preflight does not validate embedded LLVM calls, final IPA packaging/signing or an actual iPad launch; those still require the full bootstrap/device acceptance.

Host orchestration tests use synthetic command wrappers on Linux to test success/failure routing, pin enforcement, cleanup and absence of expensive build steps. They do not substitute for Apple compilation. The pinned upstream header was successfully fetched and inspected on Linux.
