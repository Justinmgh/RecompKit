#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="$(realpath "${1:?SDK path required}")"
UP="$(realpath "${2:?built ios-compiler path required}")"
OUT="$ROOT/dist"
CC="${RK_CC:-clang}"
LINKER="${RK_LINKER:-ld64.lld}"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
APP="$BUILD/Payload/RecompKit.app"
mkdir -p "$APP/toolchain/lib/clang/22" "$APP/toolchain/bin" "$APP/fixtures" "$APP/project-example" "$OUT"
VERSION="$(python3 - "$SDK/SDKSettings.json" <<'PY'
import json,re,sys
v=json.load(open(sys.argv[1]))['Version']
assert isinstance(v,str) and re.fullmatch(r'\d+(\.\d+){1,2}',v)
assert int(v.split('.')[0])>=16
print(v)
PY
)"
cp -a "$UP/llvm-ios-build/lib/clang/22/include" "$APP/toolchain/lib/clang/22/"
cp "$ROOT/fixtures/"* "$APP/fixtures/"
cp "$ROOT/fixtures/"* "$APP/project-example/"
cp "$ROOT/examples/manifest/"* "$APP/project-example/"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -c "$ROOT/examples/library/libfactor.c" -o "$BUILD/libfactor.o"
if [ "$(uname -s)" = Darwin ]; then
  "${RK_AR:-$(xcrun --find ar)}" rcs "$BUILD/libfactor.a" "$BUILD/libfactor.o"
else
  "${RK_AR:-llvm-ar}" --format=darwin rcs "$BUILD/libfactor.a" "$BUILD/libfactor.o"
fi
# Device fixture framework: flat iOS layout, install name @rpath/RKFx.framework/RKFx, unsigned.
FW="$BUILD/RKFx.framework"
mkdir -p "$FW"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -c "$ROOT/examples/framework/rkfx.c" -o "$BUILD/rkfx.o"
"$LINKER" -arch arm64 -dylib -platform_version ios 16.0 "$VERSION" -syslibroot "$SDK" -install_name @rpath/RKFx.framework/RKFx -o "$FW/RKFx" "$BUILD/rkfx.o" -lSystem
python3 - "$FW/Info.plist" <<'PY'
import plistlib,sys
plistlib.dump(dict(CFBundleIdentifier='dev.recompkit.rkfx',CFBundleName='RKFx',CFBundleExecutable='RKFx',CFBundlePackageType='FMWK',CFBundleVersion='1',CFBundleShortVersionString='1.0',MinimumOSVersion='16.0'),open(sys.argv[1],'wb'))
PY
python3 "$ROOT/scripts/prepare-examples.py" "$APP" "$BUILD/libfactor.a" "$FW"
cp "$ROOT/LICENSE" "$APP/LICENSE-RecompKit.txt"
cp "$UP/LICENSE" "$APP/LICENSE-ios-compiler.txt"
cp "$ROOT/docs/THIRD_PARTY.md" "$APP/THIRD_PARTY.txt"
if [ -f "$UP/llvm-src/llvm/LICENSE.TXT" ]; then cp "$UP/llvm-src/llvm/LICENSE.TXT" "$APP/LICENSE-LLVM.txt"; else echo "LLVM license not found" >&2; exit 1; fi
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -fobjc-arc -fblocks -O1 -I"$UP" -I"$ROOT/src" -c "$ROOT/src/main.m" -o "$BUILD/main.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -fobjc-arc -O1 -I"$ROOT/src" -c "$ROOT/src/rk_project.m" -o "$BUILD/rk_project.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_zip.c" -o "$BUILD/rk_zip.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_resources.c" -o "$BUILD/rk_resources.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_framework.c" -o "$BUILD/rk_framework.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_macho.c" -o "$BUILD/rk_macho.o"
shopt -s nullglob
LIBS=("$UP/llvm-ios-build/lib/"*.a)
(("${#LIBS[@]}">0))
test -f "$UP/out/libioscc.a"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_archive.c" -o "$BUILD/rk_archive.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -c "$ROOT/src/rk_archive_write.c" -o "$BUILD/rk_archive_write.o"
"$LINKER" -arch arm64 -platform_version ios 16.0 "$VERSION" -syslibroot "$SDK" -adhoc_codesign -dead_strip -o "$APP/RecompKit" "$BUILD/main.o" "$BUILD/rk_project.o" "$BUILD/rk_zip.o" "$BUILD/rk_resources.o" "$BUILD/rk_framework.o" "$BUILD/rk_macho.o" "$BUILD/rk_archive.o" "$BUILD/rk_archive_write.o" "$UP/out/libioscc.a" "${LIBS[@]}" -framework UIKit -framework Foundation -framework UniformTypeIdentifiers -framework CoreFoundation -framework Security -lSystem -lobjc -lc++
python3 - "$APP/Info.plist" <<'PY'
import plistlib,sys
orient=['UIInterfaceOrientationPortrait','UIInterfaceOrientationLandscapeLeft','UIInterfaceOrientationLandscapeRight']
d=dict(CFBundleIdentifier='dev.recompkit.builder', CFBundleName='RecompKit', CFBundleDisplayName='RecompKit', CFBundleExecutable='RecompKit', CFBundlePackageType='APPL',CFBundleVersion='10',CFBundleShortVersionString='0.8.0',MinimumOSVersion='16.0',UIDeviceFamily=[1,2],CFBundleSupportedPlatforms=['iPhoneOS'],UILaunchScreen={},UIFileSharingEnabled=True,LSSupportsOpeningDocumentsInPlace=True,UISupportedInterfaceOrientations=orient)
d['UISupportedInterfaceOrientations~ipad']=orient+['UIInterfaceOrientationPortraitUpsideDown']
with open(sys.argv[1],'wb') as f: plistlib.dump(d,f)
PY
python3 - "$BUILD" "$OUT/RecompKit-0.8.0-build10-bootstrap.ipa" <<'PY'
import pathlib,sys,zipfile
root=pathlib.Path(sys.argv[1])
out=pathlib.Path(sys.argv[2]); temp=out.with_suffix('.tmp')
with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as z:
    for p in sorted((root/'Payload').rglob('*')):
        if p.is_file(): z.write(p,p.relative_to(root))
with zipfile.ZipFile(temp) as z:
    assert z.testzip() is None
    assert 'Payload/RecompKit.app/RecompKit' in z.namelist()
temp.replace(out)
PY
echo "Created $OUT/RecompKit-0.8.0-build10-bootstrap.ipa; re-sign before installing."
