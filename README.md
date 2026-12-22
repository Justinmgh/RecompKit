# RecompKit

RecompKit turns an iPad into a local development and build environment for native applications. It lets you compile C, C++ and Objective-C projects directly on the device, without needing a Mac, a virtual machine or a cloud build for each change. It is useful for developing, testing and porting native software to iPadOS.

## Features

- Build native ARM64 apps (IPA), static libraries and frameworks.
- Reuse previously compiled files to speed up rebuilds.
- Import projects and updates from ZIP files, with local build logs.
- Prepare larger projects with multiple dependencies and host-side CMake import tools.

## Project status

| Version | Status |
| --- | --- |
| Build 8 | Published bootstrap and older source baseline |
| Build 29 | Native framework test passed on iPad |
| Build 30 (v0.28.0) | Local development source; 241 host tests passed, device acceptance pending |

Build 30 adds dependency-aware workspaces. Full on-device CMake execution and real MoltenVK validation are still pending.

## Getting started

Start with the [bootstrap instructions](docs/BOOTSTRAP.md). You need your own authorized iPhoneOS SDK and a way to sign exported apps. The SDK and signing certificates are not included.

The latest [local development sources and Build 30 update](local-development/README.md) are kept separately from the older bootstrap while device testing continues.

## Documentation & credits

[Roadmap](docs/ROADMAP.md) · [Project format](docs/MANIFEST.md) · [Third-party notices](docs/THIRD_PARTY.md) · [GPL-3.0 license](LICENSE)

Built on ios-compiler by mezyqq and its upstream contributors, and LLVM/Clang.
