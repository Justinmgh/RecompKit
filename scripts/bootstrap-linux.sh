#!/usr/bin/env bash
# Build the embedded compiler on Linux/WSL. An authorized, locally supplied SDK is mandatory.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="$(realpath "${1:?Usage: bootstrap-linux.sh /path/to/iPhoneOS.sdk}")"
WORK="${RK_WORK_DIR:-$ROOT/.work}"
PIN="$(cat "$ROOT/scripts/ios-compiler-pin.txt")"
[[ "$PIN" =~ ^[0-9a-f]{40}$ ]] || { echo "Invalid ios-compiler pin" >&2; exit 2; }
for tool in git python3 clang clang++ llvm-ar cmake ninja ld64.lld lld curl tar make; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 2; }
done
test -f "$SDK/SDKSettings.json" && test -f "$SDK/System/Library/Frameworks/UIKit.framework/UIKit.tbd"
mkdir -p "$WORK"
WORK="$(realpath "$WORK")"
UP="$WORK/ios-compiler"
if [ ! -d "$UP/.git" ]; then git clone https://github.com/mezyqq/ios-compiler.git "$UP"; fi
git -C "$UP" checkout --detach "$PIN"
# Adapt only the SDK location; do not download or redistribute an unofficial SDK.
python3 "$ROOT/scripts/adapt_upstream.py" --platform linux "$UP/build-llvm.sh" "$UP/build-recompkit.sh"
export RK_SDK="$SDK" J="${J:-2}"
# The upstream build is substantial; use a persistent directory and resume if interrupted.
(cd "$UP" && bash build-recompkit.sh && make SDK="$SDK")
R="$UP/llvm-ios-build/lib/clang/22/include"
if ! test -f "$R/arm_neon.h"; then
  ninja -C "$UP/llvm-ios-build" clang-resource-headers
fi
test -f "$R/arm_neon.h" || { echo "LLVM resource headers absent" >&2; exit 1; }
"$ROOT/scripts/package-linux.sh" "$SDK" "$UP"
