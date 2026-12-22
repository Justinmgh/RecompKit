# Local development – Build 30

This directory preserves the current local RecompKit development sources, host tools, tests, and the workspace example. It is a **source overlay**, not a complete standalone compiler or a replacement for the Build 8 bootstrap. Unchanged upstream and self-host files, compiled compiler libraries, Apple SDKs, signing material and build outputs are not included.

- `src/`: current locally maintained source files through Build 30.
- `scripts/`, `tests/`, `docs/`: local development tools and engineering notes. Some require the full matching self-host source tree or a configured host environment.
- `build30/update/`: exact source update payload for an intact Build 29 self-host project. ZIP the **contents** of this folder for the existing ZIP importer.
- `build30/RKWorkspace30/`: native workspace acceptance example; ZIP its contents for import.

## Validation

Build 29 passed the native framework/ABI test on iPad. Build 30 passed 241 local host regression tests before publication; its native iPad build, signing and runtime tests remain pending. The workspace example should report ABI 30 and result 12934. MoltenVK is optional and its real device path is not yet verified.

No game code or assets are included. The source follows the repository's existing license and upstream notices.
