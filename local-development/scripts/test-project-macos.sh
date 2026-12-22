#!/usr/bin/env bash
# Cheap host smoke test of preprocessed-language modes with Apple's device SDK.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${1:?iPhoneOS SDK required}"
OUT="${2:?temporary test dir required}"
CC="$(xcrun --find clang)"
for item in 'helper.c c cpp-output' 'math.cpp c++ c++-cpp-output' 'main.m objective-c objective-c-cpp-output' 'bridge.mm objective-c++ objective-c++-cpp-output'; do
  read -r name lang pre <<< "$item"
  flags=(-target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -fno-modules)
  case "$lang" in *++) flags+=(-std=c++20);; c) flags+=(-std=c17);; esac
  case "$lang" in objective-c*) flags+=(-fobjc-arc);; esac
  "$CC" "${flags[@]}" -DRK_MULTIPLIER=12 -E -x "$lang" "$ROOT/fixtures/$name" -o "$OUT/$name.pp"
  "$CC" "${flags[@]}" -c -x "$pre" "$OUT/$name.pp" -o "$OUT/$name.o"
  test -s "$OUT/$name.o"
done
echo "Preprocessed device-language modes passed Apple Clang smoke test"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -c "$ROOT/examples/library/libfactor.c" -o "$OUT/libfactor.o"
"$(xcrun --find ar)" rcs "$OUT/libfactor.a" "$OUT/libfactor.o"
xcrun --sdk macosx clang -std=c11 -Wall -Wextra -Werror -I"$ROOT/src" "$ROOT/tests/archive_driver.c" "$ROOT/src/rk_archive.c" -o "$OUT/archive-test"
"$OUT/archive-test" "$OUT/libfactor.a"
echo "Indexed ARM64 iOS static archive passed preflight"
# Exercise the exact device writer on real ARM64 iOS objects before compiling LLVM.
xcrun --sdk macosx clang -std=c11 -Wall -Wextra -Werror -I"$ROOT/src" "$ROOT/tests/archive_write_driver.c" "$ROOT/src/rk_archive_write.c" "$ROOT/src/rk_archive.c" -o "$OUT/archive-write"
cat > "$OUT/left.c" <<'C'
extern int rk_right(void);
int rk_left(void) { return rk_right() + 2; }
C
cat > "$OUT/right.c" <<'C'
int rk_right(void) { return 7; }
C
cat > "$OUT/app.c" <<'C'
extern int rk_left(void);
int main(void) { return rk_left() == 9 ? 0 : 1; }
C
for obj in left right app; do
  "$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -O1 -c "$OUT/$obj.c" -o "$OUT/$obj.o"
done
"$OUT/archive-write" "$OUT/librkleft.a" "$OUT/left.o"
"$OUT/archive-write" "$OUT/librkright.a" "$OUT/right.o"
"$OUT/archive-write" "$OUT/libboth.a" "$OUT/left.o" "$OUT/right.o"
"$OUT/archive-write" "$OUT/libboth-repeat.a" "$OUT/left.o" "$OUT/right.o"
cmp "$OUT/libboth.a" "$OUT/libboth-repeat.a"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" "$OUT/app.o" "$OUT/librkleft.a" "$OUT/librkright.a" -o "$OUT/link-two-archives"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" "$OUT/app.o" "$OUT/libboth.a" -o "$OUT/link-multi-member"
test -s "$OUT/link-two-archives" && test -s "$OUT/link-multi-member"
echo "Generated deterministic device archives passed real Apple linker smoke tests"

# Build 11 extended settings: preprocess a forced header exactly once and
# pass the code-generation options to both phases. Not an embedded LLVM test.
cat > "$OUT/rk-forced.h" <<'C'
struct RKForced { int value; };
#define RK_FORCED_VALUE 42
C
cat > "$OUT/rk-forced.cpp" <<'CPP'
extern "C" int rk_forced_result() { RKForced result{RK_FORCED_VALUE}; return result.value; }
CPP
extended=(-target arm64-apple-ios16.0 -isysroot "$SDK" -O2 -fno-modules -std=c++20 -fwrapv -fno-strict-aliasing -fno-omit-frame-pointer)
"$CC" "${extended[@]}" -include "$OUT/rk-forced.h" -E -x c++ "$OUT/rk-forced.cpp" -o "$OUT/rk-forced.pp"
"$CC" "${extended[@]}" -c -x c++-cpp-output "$OUT/rk-forced.pp" -o "$OUT/rk-forced.o"
cat > "$OUT/rk-sdk-link.m" <<'OBJC'
#import <Metal/Metal.h>
#include <zlib.h>
extern int rk_forced_result(void);
int main(void) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        return rk_forced_result() == 42 && compressBound(12) >= 12 && device ? 0 : 1;
    }
}
OBJC
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" -fobjc-arc -c "$OUT/rk-sdk-link.m" -o "$OUT/rk-sdk-link.o"
"$CC" -target arm64-apple-ios16.0 -isysroot "$SDK" "$OUT/rk-sdk-link.o" "$OUT/rk-forced.o" \
    -weak_framework Metal -lz -framework Foundation -lc++ -o "$OUT/rk-extended-link"
test -s "$OUT/rk-extended-link"
echo "Extended flags and SDK weak framework/system-library link passed Apple preflight"
