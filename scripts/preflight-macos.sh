#!/usr/bin/env bash
# Apple SDK/Foundation/device syntax checks only. Never builds embedded LLVM.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PIN="$(cat "$ROOT/scripts/ios-compiler-pin.txt")"
if [[ ! "$PIN" =~ ^[0-9a-f]{40}$ ]]; then echo "Invalid ios-compiler pin" >&2; exit 2; fi
if [[ $# -gt 1 ]]; then echo "Usage: bash scripts/preflight-macos.sh [existing ios-compiler git checkout]" >&2; exit 2; fi
test "$(uname -s)" = Darwin || { echo "macOS required" >&2; exit 2; }
for tool in git xcrun xcodebuild; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
SDK_VERSION="$(xcrun --sdk iphoneos --show-sdk-version)"
if [[ ! -f "$SDK/SDKSettings.json" || ! -f "$SDK/System/Library/Frameworks/UIKit.framework/UIKit.tbd" ]]; then
  echo "Incomplete installed iPhoneOS SDK" >&2; exit 2
fi
CC="$(xcrun --find clang)"
HOST_TEST="$(mktemp -d)"
trap 'rm -rf "$HOST_TEST"' EXIT
mkdir "$HOST_TEST/include"
if [[ $# -eq 1 ]]; then
  # Read the pinned blob, not a possibly modified working-tree header.
  UP="$1"
else
  # No checkout, submodules, build scripts, SDK downloads or LLVM source builds.
  UP="$HOST_TEST/upstream"
  git init -q "$UP"
  git -C "$UP" fetch --no-tags --depth=1 https://github.com/mezyqq/ios-compiler.git "$PIN"
  test "$(git -C "$UP" rev-parse FETCH_HEAD)" = "$PIN"
fi
git -C "$UP" show "$PIN:ioscc.h" > "$HOST_TEST/include/ioscc.h"
test -s "$HOST_TEST/include/ioscc.h"
xcodebuild -version
echo "Preflight: SDK $SDK_VERSION, pinned ioscc $PIN; no embedded LLVM build"
echo "Checking SDK import"
xcrun --sdk macosx clang -fobjc-arc -Wall -Wextra -Werror -I"$ROOT/src" "$ROOT/tests/sdk_driver.m" -framework Foundation -o "$HOST_TEST/sdk-test"
"$HOST_TEST/sdk-test"
echo "Checking project manifest, cache and retention"
xcrun --sdk macosx clang -Wall -Wextra -Werror -c "$ROOT/src/rk_resources.c" -o "$HOST_TEST/resources.o"
xcrun --sdk macosx clang -Wall -Wextra -Werror -c "$ROOT/src/rk_framework.c" -o "$HOST_TEST/framework.o"
xcrun --sdk macosx clang -fobjc-arc -Wall -Wextra -Werror -Wno-deprecated-declarations -I"$ROOT/src" "$ROOT/tests/project_driver.m" "$ROOT/src/rk_project.m" "$HOST_TEST/resources.o" "$HOST_TEST/framework.o" -framework Foundation -framework CoreFoundation -o "$HOST_TEST/project-test"
"$HOST_TEST/project-test"
echo "Checking Apple archive writer and preprocessed language modes"
bash "$ROOT/scripts/test-project-macos.sh" "$SDK" "$HOST_TEST"
echo "Checking ARM64 iOS dylib link and runtime paths"
bash "$ROOT/scripts/test-framework-macos.sh" "$SDK" "$HOST_TEST"
echo "Checking iPadOS application and C sources"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -fobjc-arc -fblocks -Werror=implicit-function-declaration -Werror=objc-method-access -fsyntax-only -I"$HOST_TEST/include" -I"$ROOT/src" "$ROOT/src/main.m" "$ROOT/src/rk_project.m"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -std=c17 -Werror=implicit-function-declaration -fsyntax-only "$ROOT/src/rk_zip.c" "$ROOT/src/rk_resources.c" "$ROOT/src/rk_framework.c" "$ROOT/src/rk_macho.c" "$ROOT/src/rk_archive.c" "$ROOT/src/rk_archive_write.c"
echo "Apple preflight passed. Embedded LLVM, IPA packaging and device launch were not tested."
