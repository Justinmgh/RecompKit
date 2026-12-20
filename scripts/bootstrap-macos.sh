#!/usr/bin/env bash
# First-time bootstrap on macOS, using Apple's installed iPhoneOS SDK.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PIN="$(cat "$ROOT/scripts/ios-compiler-pin.txt")"
[[ "$PIN" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid ios-compiler pin" >&2; exit 2; }
WORK="${RK_WORK_DIR:-$ROOT/.work}"
test "$(uname -s)" = Darwin || { echo "macOS required"; exit 2; }
for t in git python3 xcrun xcodebuild cmake ninja curl tar make; do
  command -v "$t" >/dev/null || { echo "Missing tool: $t"; exit 2; }
done
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
SDK_VERSION="$(xcrun --sdk iphoneos --show-sdk-version)"
test -f "$SDK/SDKSettings.json" && test -f "$SDK/System/Library/Frameworks/UIKit.framework/UIKit.tbd"
# Exact toolchain identity, independent of RecompKit application sources.
# The pinned upstream recipe fixes LLVM 22.1.8; changing the recipe or adapter
# invalidates the cache. No prefix/fuzzy reuse of compiled libraries.
export PATH="$(dirname "$(xcrun --find clang)"):$PATH"
IDENTITY="$( { xcodebuild -version; clang --version; cmake --version; ninja --version; printf '%s\n' "$SDK" "$SDK_VERSION" "$PIN" "$(uname -m)"; shasum -a 256 < "$SDK/SDKSettings.json"; shasum -a 256 < "$ROOT/scripts/adapt_upstream.py"; shasum -a 256 < "$ROOT/scripts/bootstrap-macos.sh"; shasum -a 256 < "$ROOT/scripts/prebuilt-toolchain.py"; } | shasum -a 256 | cut -d' ' -f1 )"
if [[ "${1:-}" == --identity && $# == 1 ]]; then printf '%s\n' "$IDENTITY"; exit 0; fi
if [[ $# != 0 ]]; then echo "Usage: $0 [--identity]" >&2; exit 2; fi
mkdir -p "$WORK"; WORK="$(cd "$WORK" && pwd)"
CACHE="${RK_PREBUILT_ROOT:-$WORK/prebuilt}/$IDENTITY"
UP="$WORK/ios-compiler-$IDENTITY"
export RK_SDK="$SDK" J="${J:-3}" RK_CACHE_LAUNCHER=""
if command -v ccache >/dev/null; then
  export RK_CACHE_LAUNCHER="$(command -v ccache)"
fi
echo "Build identity $IDENTITY, iPhoneOS SDK $SDK_VERSION, host $(uname -m), jobs $J"
df -h "$WORK"
# Always run the actual Apple preflight, even when skipping the expensive LLVM build.
if [[ "${RK_FORCE_LLVM:-0}" != 1 ]] && python3 "$ROOT/scripts/prebuilt-toolchain.py" verify "$CACHE" "$IDENTITY"; then
  echo "Verified prebuilt LLVM cache hit"
  bash "$ROOT/scripts/preflight-macos.sh"
  PACKAGE_SOURCE="$CACHE"
else
  echo "LLVM cache miss or forced rebuild"
  if [ ! -d "$UP/.git" ]; then git clone https://github.com/mezyqq/ios-compiler.git "$UP"; fi
  git -C "$UP" checkout --detach "$PIN"
  python3 "$ROOT/scripts/adapt_upstream.py" --platform macos "$UP/build-llvm.sh" "$UP/build-recompkit.sh"
  bash "$ROOT/scripts/preflight-macos.sh" "$UP"
  bash -n "$UP/build-recompkit.sh"
  (cd "$UP" && bash build-recompkit.sh && make SDK="$SDK")
  R="$UP/llvm-ios-build/lib/clang/22/include"
  if ! test -f "$R/arm_neon.h"; then
    ninja -C "$UP/llvm-ios-build" clang-resource-headers
  fi
  test -f "$R/arm_neon.h" || { echo "LLVM resource headers absent" >&2; exit 1; }
  PACKAGE_SOURCE="$UP"
fi
export RK_CC="$(xcrun --find clang)" RK_LINKER="$(xcrun --find ld)"
"$ROOT/scripts/package-linux.sh" "$SDK" "$PACKAGE_SOURCE"
# Publish only after a successful link/package. Cached binaries stay in trusted
# build storage, never in the repository or a public release.
if [[ "$PACKAGE_SOURCE" == "$UP" ]]; then
  python3 "$ROOT/scripts/prebuilt-toolchain.py" stage "$CACHE" "$IDENTITY" --source "$UP"
  # Tells the workflow a new verified entry exists to be saved (also replaces a corrupt one).
  : > "$(dirname "$CACHE")/.rk-staged-$IDENTITY"
fi
# Verify generated architecture and archive on macOS. This is not a device launch.
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
# Static layout/Mach-O/framework/resource checks (host-test stubs set RK_SKIP_IPA_VERIFY=1).
if [[ "${RK_SKIP_IPA_VERIFY:-0}" != 1 ]]; then
  python3 "$ROOT/scripts/verify-ipa.py" "$ROOT/dist/RecompKit-0.8.0-build10-bootstrap.ipa" --selfhost \
    --resource fixtures --resource project-framework/Vendor/RKFx.framework/RKFx
fi
unzip -q "$ROOT/dist/RecompKit-0.8.0-build10-bootstrap.ipa" -d "$TMP"
file "$TMP/Payload/RecompKit.app/RecompKit"
xcrun vtool -show-build "$TMP/Payload/RecompKit.app/RecompKit"
codesign --verify --strict "$TMP/Payload/RecompKit.app/RecompKit" || echo "Host ad-hoc check failed: re-sign with the normal installer and inspect the log."
