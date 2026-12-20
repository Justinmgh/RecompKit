#!/usr/bin/env python3
"""Verify an exported self-host project: lock hashes, manifest references, archives, no links."""
import hashlib, json, pathlib, sys

REQUIRED_LICENSES = ("LICENSE-RecompKit.txt", "LICENSE-ios-compiler.txt", "LICENSE-LLVM.txt")
FLAGS_MIN_FRAMEWORKS = {"UIKit", "Foundation", "UniformTypeIdentifiers", "CoreFoundation", "Security"}


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def indexed_archive(path):
    with open(path, "rb") as f:
        head = f.read(128)
    # Apple/BSD archives carry a __.SYMDEF* member first; GNU-style uses "/".
    return head.startswith(b"!<arch>\n") and (b"__.SYMDEF" in head or head[8:9] == b"/")


def verify(root):
    root = pathlib.Path(root)
    problems = []
    if root.is_symlink() or not root.is_dir():
        return ["not a directory"]
    actual = {}
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            problems.append(f"symlink: {p.relative_to(root)}")
        elif p.is_file():
            actual[p.relative_to(root).as_posix()] = p
    try:
        lock = json.loads((root / "selfhost.lock.json").read_text())
        manifest = json.loads((root / "recompkit.json").read_text())
    except (OSError, ValueError) as exc:
        return problems + [f"unreadable lock or manifest: {exc}"]
    files = lock.get("files", {})
    for name, digest in files.items():
        if name not in actual:
            problems.append(f"missing: {name}")
        elif sha(actual[name]) != digest:
            problems.append(f"hash mismatch: {name}")
    for name in actual:
        if name not in files and name not in ("selfhost.lock.json", "recompkit.json"):
            problems.append(f"unlocked file: {name}")
    if "recompkit.json" in files and files["recompkit.json"] != sha(root / "recompkit.json"):
        problems.append("hash mismatch: recompkit.json")
    if manifest.get("schema") != 2 or manifest.get("product_type", "app") != "app":
        problems.append("manifest must be a schema 2 app")
    if not FLAGS_MIN_FRAMEWORKS <= set(manifest.get("frameworks", [])):
        problems.append("manifest lacks required system frameworks")
    if manifest.get("file_sharing") is not True:
        problems.append("file_sharing must be true so the app appears in Files")
    for source in manifest.get("sources", []):
        if source not in actual:
            problems.append(f"manifest source missing: {source}")
    libs = manifest.get("static_libraries", [])
    if not libs or libs[0] != "libs/libioscc.a":
        problems.append("libioscc.a must be the first static library")
    if len(libs) != len(set(libs)) or len(libs) > 128:
        problems.append("static libraries duplicated or over 128")
    for lib in libs:
        if lib not in actual:
            problems.append(f"manifest library missing: {lib}")
        elif not indexed_archive(actual[lib]):
            problems.append(f"not an indexed archive: {lib}")
    for item in manifest.get("resources", []):
        if not any(n == item or n.startswith(item + "/") for n in actual):
            problems.append(f"manifest resource missing: {item}")
    for lic in REQUIRED_LICENSES:
        if lic not in actual:
            problems.append(f"missing license: {lic}")
    for needed in ("include/ioscc.h", "toolchain/lib/clang/22/include/arm_neon.h"):
        if needed not in actual:
            problems.append(f"missing: {needed}")
    return problems


def main():
    if len(sys.argv) != 2:
        print("usage: verify-selfhost.py PROJECT_DIR", file=sys.stderr)
        return 64
    problems = verify(sys.argv[1])
    for p in problems:
        print("selfhost:", p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
