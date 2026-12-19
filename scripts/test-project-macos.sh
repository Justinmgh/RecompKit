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
