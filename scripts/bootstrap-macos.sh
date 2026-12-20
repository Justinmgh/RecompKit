#!/usr/bin/env bash
# First-time bootstrap on macOS, using Apple's installed iPhoneOS SDK.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PIN=68c641b8a7463012ed04e6ca486a3bbdf10d23e9
WORK="${RK_WORK_DIR:-$ROOT/.work}"
test "$(uname -s)" = Darwin || { echo "macOS required"; exit 2; }
for t in git python3 xcrun xcodebuild cmake ninja curl tar make; do
  command -v "$t" >/dev/null || { echo "Missing tool: $t"; exit 2; }
done
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
SDK_VERSION="$(xcrun --sdk iphoneos --show-sdk-version)"
test -f "$SDK/SDKSettings.json" && test -f "$SDK/System/Library/Frameworks/UIKit.framework/UIKit.tbd"
# Use separate build trees for different Xcode versions/SDK paths and adapter revisions.
# Cache compilation outputs via ccache, never reuse stale CMake state across configurations.
IDENTITY="$( { xcodebuild -version; printf '%s\n' "$SDK" "$SDK_VERSION" "$PIN" "$(uname -m)"; shasum -a 256 "$ROOT/scripts/adapt_upstream.py"; } | shasum -a 256 | cut -c1-16 )"
mkdir -p "$WORK"; WORK="$(cd "$WORK" && pwd)"
UP="$WORK/ios-compiler-$IDENTITY"
if [ ! -d "$UP/.git" ]; then git clone https://github.com/mezyqq/ios-compiler.git "$UP"; fi
git -C "$UP" checkout --detach "$PIN"
python3 "$ROOT/scripts/adapt_upstream.py" --platform macos "$UP/build-llvm.sh" "$UP/build-recompkit.sh"
export RK_SDK="$SDK" J="${J:-3}" RK_CACHE_LAUNCHER=""
if command -v ccache >/dev/null; then
  export RK_CACHE_LAUNCHER="$(command -v ccache)"
fi
# Apple's host toolchain. The embedded LLD itself comes from LLVM.
export PATH="$(dirname "$(xcrun --find clang)"):$PATH"
echo "Build identity $IDENTITY, iPhoneOS SDK $SDK_VERSION, host $(uname -m), jobs $J"
df -h "$WORK"
# Diagnose application and SDK errors before the expensive LLVM build.
echo "Preflight: application source and SDK compatibility"
(
  HOST_TEST="$(mktemp -d)"
  trap 'rm -rf "$HOST_TEST"' EXIT
  xcrun --sdk macosx clang -fobjc-arc -Wall -Wextra -Werror -I"$ROOT/src" "$ROOT/tests/sdk_driver.m" -framework Foundation -o "$HOST_TEST/sdk-test"
  "$HOST_TEST/sdk-test"
  xcrun --sdk macosx clang -fobjc-arc -Wall -Wextra -Werror -Wno-deprecated-declarations -I"$ROOT/src" "$ROOT/tests/project_driver.m" "$ROOT/src/rk_project.m" -framework Foundation -framework CoreFoundation -o "$HOST_TEST/project-test"
  "$HOST_TEST/project-test"
  bash "$ROOT/scripts/test-project-macos.sh" "$SDK" "$HOST_TEST"
)
"$(xcrun --find clang)" -target arm64-apple-ios16.0 -isysroot "$SDK" -fobjc-arc -fblocks -fsyntax-only -I"$UP" -I"$ROOT/src" "$ROOT/src/main.m" "$ROOT/src/rk_project.m"
"$(xcrun --find clang)" -target arm64-apple-ios16.0 -isysroot "$SDK" -fsyntax-only "$ROOT/src/rk_zip.c" "$ROOT/src/rk_macho.c" "$ROOT/src/rk_archive.c" "$ROOT/src/rk_archive_write.c"
bash -n "$UP/build-recompkit.sh"
(cd "$UP" && bash build-recompkit.sh && make SDK="$SDK")
R="$UP/llvm-ios-build/lib/clang/22/include"
if ! test -f "$R/arm_neon.h"; then
  ninja -C "$UP/llvm-ios-build" clang-resource-headers
fi
test -f "$R/arm_neon.h" || { echo "LLVM resource headers absent"; exit 1; }
export RK_CC="$(xcrun --find clang)" RK_LINKER="$(xcrun --find ld)"
"$ROOT/scripts/package-linux.sh" "$SDK" "$UP"
# Verify generated architecture and archive on macOS. This is not a device launch.
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
unzip -q "$ROOT/dist/RecompKit-0.7.0-build9-bootstrap.ipa" -d "$TMP"
file "$TMP/Payload/RecompKit.app/RecompKit"
xcrun vtool -show-build "$TMP/Payload/RecompKit.app/RecompKit"
codesign --verify --strict "$TMP/Payload/RecompKit.app/RecompKit" || echo "Host ad-hoc check failed: re-sign with the normal installer and inspect the log."
