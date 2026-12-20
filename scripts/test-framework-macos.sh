#!/usr/bin/env bash
# Real ARM64 iOS dylib: build, validate with rk_framework.c, link an app against it, inspect runtime paths.
# Requires macOS + iPhoneOS SDK. Nothing is installed or signed; device loading is NOT tested here.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${1:?iPhoneOS SDK required}"
OUT="${2:?temporary test dir required}"
CC="$(xcrun --find clang)"
FW="$OUT/fw/RKFx.framework"
mkdir -p "$FW"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -dynamiclib -install_name @rpath/RKFx.framework/RKFx \
  "$ROOT/examples/framework/rkfx.c" -o "$FW/RKFx"
cat > "$FW/Info.plist" <<'PL'
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict><key>CFBundleExecutable</key><string>RKFx</string><key>CFBundlePackageType</key><string>FMWK</string></dict></plist>
PL
xcrun --sdk macosx clang -std=c11 -Wall -Wextra -Werror -I"$ROOT/src" "$ROOT/tests/framework_check_driver.c" "$ROOT/src/rk_framework.c" -o "$OUT/framework-check"
"$OUT/framework-check" framework "$FW" | tee "$OUT/fw.txt"
grep -q 'install_name=@rpath/RKFx.framework/RKFx platform=2 ' "$OUT/fw.txt"
# A macOS-platform dylib must be rejected (reason 3 = wrong platform).
MAC_SDK="$(xcrun --sdk macosx --show-sdk-path)"
"$CC" -target arm64-apple-macos13.0 -isysroot "$MAC_SDK" -dynamiclib -install_name @rpath/RKFx.framework/RKFx "$ROOT/examples/framework/rkfx.c" -o "$OUT/mac.dylib"
rc=0; "$OUT/framework-check" dylib "$OUT/mac.dylib" 2>/dev/null || rc=$?
test "$rc" = 3
# Link exactly like the builder: dylib as a direct input plus -rpath @executable_path/Frameworks.
cat > "$OUT/fxmain.c" <<'C'
extern int rk_fx_value(void);
int main(void) { return rk_fx_value() == 21 ? 0 : 1; }
C
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -c "$OUT/fxmain.c" -o "$OUT/fxmain.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" "$OUT/fxmain.o" "$FW/RKFx" -Wl,-rpath,@executable_path/Frameworks -o "$OUT/fxapp"
xcrun otool -L "$OUT/fxapp" | grep -q '@rpath/RKFx.framework/RKFx'
xcrun otool -l "$OUT/fxapp" | grep -A2 LC_RPATH | grep -q '@executable_path/Frameworks'
echo "ARM64 iOS dylib link and runtime-path inspection passed (not executed on a device)"
