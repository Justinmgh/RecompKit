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
