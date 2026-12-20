#!/usr/bin/env python3
"""Stage and verify a package-ready toolchain from a trusted local bootstrap."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

MANIFEST = "rk-toolchain.json"
HEADERS = "llvm-ios-build/lib/clang/22/include/"
LIB = "llvm-ios-build/lib/"
REQUIRED = {"ioscc.h", "LICENSE", "llvm-src/llvm/LICENSE.TXT",
            "out/libioscc.a", HEADERS + "arm_neon.h"}
MAX_FILES = 20000


def regular(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"Not a regular file: {path}")
    return path


def directory(path):
    if not stat.S_ISDIR(path.lstat().st_mode):
        raise ValueError(f"Not a directory: {path}")
    return path


def under(root, relative):
    p = root
    for part in Path(relative).parts[:-1]:
        p = directory(p / part)
    return regular(root / relative)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return {"size": path.stat().st_size, "sha256": h.hexdigest()}


def allowed(name):
    return name in REQUIRED or name.startswith(HEADERS) or (
        name.startswith(LIB) and "/" not in name[len(LIB):] and name.endswith(".a"))


def walk(root):
    for entry in sorted(directory(root).iterdir()):
        mode = entry.lstat().st_mode
        if stat.S_ISDIR(mode):
            yield from walk(entry)
        elif stat.S_ISREG(mode):
            yield entry
        else:
            raise ValueError(f"Unsupported filesystem entry: {entry}")


def selected(root):
    files = {name: under(root, name) for name in REQUIRED}
    libdir = directory(directory(root / "llvm-ios-build") / "lib")
    for p in libdir.glob("*.a"):
        files[p.relative_to(root).as_posix()] = regular(p)
    for p in walk(directory(libdir / "clang") / "22" / "include"):
        # Check all parent components, including the version directory.
        name = p.relative_to(root).as_posix()
        files[name] = under(root, name)
    return files


def check_inventory(files):
    if not REQUIRED <= set(files):
        raise ValueError("Missing mandatory toolchain files")
    if len(files) > MAX_FILES or not any(
        name.startswith(LIB) and name.endswith(".a") for name in files
    ):
        raise ValueError("Invalid archive/file inventory")
    for name in files:
        if not allowed(name) or not re.fullmatch(r"[A-Za-z0-9_+./-]+", name) or any(
            x in ("", ".", "..") for x in name.split("/")
        ):
            raise ValueError(f"Unexpected cached path: {name}")


def verify(root, key):
    directory(root)
    manifest = regular(root / MANIFEST)
    if manifest.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("Oversized toolchain manifest")
    data = json.loads(manifest.read_text())
    if not isinstance(data, dict) or type(data.get("schema")) is not int or data.get("schema") != 1 or data.get("key") != key:
        raise ValueError("Toolchain identity mismatch")
    files = data.get("files")
    if not isinstance(files, dict):
        raise ValueError("Invalid toolchain inventory")
    check_inventory(files)
    actual = {p.relative_to(root).as_posix(): p for p in walk(root)}
    if set(actual) != set(files) | {MANIFEST}:
        raise ValueError("Unexpected or missing toolchain files")
    for name, metadata in files.items():
        if digest(actual[name]) != metadata:
            raise ValueError(f"Toolchain checksum mismatch: {name}")


def stage(source, root, key):
    directory(source)
    files = selected(source)
    check_inventory(files)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rk-stage-", dir=root.parent) as temp:
        dest = Path(temp) / "toolchain"
        dest.mkdir()
        inventory = {}
        for name, path in sorted(files.items()):
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            inventory[name] = digest(target)
        (dest / MANIFEST).write_text(json.dumps(
            {"schema": 1, "key": key, "files": inventory}, sort_keys=True) + "\n")
        verify(dest, key)
        quarantine = None
        if os.path.lexists(root):
            # Keep the most recent invalid directory for inspection.
            quarantine = Path(tempfile.mkdtemp(prefix=".rk-invalid-", dir=root.parent))
            root.rename(quarantine / "toolchain")
        dest.rename(root)
        # Older quarantines are tool-created copies; prune so storage cannot grow unbounded.
        for old in root.parent.glob(".rk-invalid-*"):
            if old != quarantine and old.is_dir() and not old.is_symlink():
                shutil.rmtree(old, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("verify", "stage"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("key")
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{64}", args.key):
        parser.error("Expected a complete SHA-256 identity")
    try:
        if args.mode == "stage":
            if args.source is None:
                parser.error("--source is required")
            stage(args.source, args.cache, args.key)
        else:
            verify(args.cache, args.key)
    except (OSError, ValueError, RecursionError) as exc:
        parser.exit(2, f"Toolchain cache rejected: {exc}\n")


if __name__ == "__main__":
    main()
