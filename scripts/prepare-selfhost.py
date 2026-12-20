#!/usr/bin/env python3
"""Prepare a portable RecompKit self-hosting project from a verified prebuilt toolchain.

The output directory can be copied to Files > On My iPad > RecompKit > Projects and built
with RecompKit itself. It contains the RecompKit sources, ioscc/LLVM static libraries, the
Clang resource headers (as bundle resources), licenses and a schema 2 recompkit.json that
reproduces scripts/package-linux.sh, except external signing (see docs/SELF_HOSTING.md).

Nothing is built or executed. The toolchain is verified against its identity key first,
output is assembled in a sibling temp directory and renamed only on success, and
selfhost.lock.json records a SHA-256 for every produced file (deterministic output).
"""
import argparse, hashlib, importlib.util, json, pathlib, re, shutil, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("prebuilt", ROOT / "scripts/prebuilt-toolchain.py")
prebuilt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(prebuilt)

def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verifier = _load("verify_selfhost", "verify-selfhost.py")
VERSION, BUILD = "0.8.0", "10"
BUNDLE_ID = "dev.recompkit.selfhost"
FRAMEWORKS = ["UIKit", "Foundation", "UniformTypeIdentifiers", "CoreFoundation", "Security"]
MAX_STATIC_LIBRARIES = 128
MAX_RESOURCE_FILES, MAX_RESOURCE_BYTES = 4096, 256 << 20


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def put(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dst)


def assemble(toolchain, key, dest, samples=None):
    prebuilt.verify(toolchain, key)  # identity, inventory, symlinks and checksums
    toolchain = pathlib.Path(toolchain)
    src_files = sorted(p for p in (ROOT / "src").iterdir() if p.suffix in (".c", ".m", ".h") and p.is_file() and not p.is_symlink())
    sources = [p for p in src_files if p.suffix in (".c", ".m")]
    if not sources:
        raise ValueError("no RecompKit sources found")
    for p in src_files:
        put(p, dest / "src" / p.name)
    put(toolchain / "ioscc.h", dest / "include/ioscc.h")
    put(toolchain / "out/libioscc.a", dest / "libs/libioscc.a")
    libs = ["libs/libioscc.a"]
    for lib in sorted((toolchain / "llvm-ios-build/lib").glob("*.a")):
        put(lib, dest / "libs/llvm" / lib.name)
        libs.append(f"libs/llvm/{lib.name}")
    if len(libs) > MAX_STATIC_LIBRARIES:
        raise ValueError(f"{len(libs)} static libraries exceed the manifest limit of {MAX_STATIC_LIBRARIES}")
    headers = toolchain / prebuilt.HEADERS
    for p in sorted(headers.rglob("*")):
        if p.is_file():
            put(p, dest / "toolchain/lib/clang/22/include" / p.relative_to(headers))
    put(ROOT / "LICENSE", dest / "LICENSE-RecompKit.txt")
    put(toolchain / "LICENSE", dest / "LICENSE-ios-compiler.txt")
    put(toolchain / "llvm-src/llvm/LICENSE.TXT", dest / "LICENSE-LLVM.txt")
    put(ROOT / "docs/THIRD_PARTY.md", dest / "THIRD_PARTY.txt")
    for p in sorted((ROOT / "fixtures").iterdir()):
        if p.is_file():
            put(p, dest / "fixtures" / p.name)
            put(p, dest / "project-example" / p.name)
    for p in sorted((ROOT / "examples/manifest").iterdir()):
        if p.is_file():
            put(p, dest / "project-example" / p.name)
    resources = ["toolchain", "fixtures", "project-example", "LICENSE-RecompKit.txt",
                 "LICENSE-ios-compiler.txt", "LICENSE-LLVM.txt", "THIRD_PARTY.txt"]
    count = total = 0
    for name in resources:
        base = dest / name
        for p in ([base] if base.is_file() else base.rglob("*")):
            if p.is_file():
                count += 1
                total += p.stat().st_size
    if count > MAX_RESOURCE_FILES or total > MAX_RESOURCE_BYTES:
        raise ValueError(f"resources exceed limits ({count} files, {total} bytes)")
    if samples:
        # Sample projects (library, archives, resources, framework) as sibling projects, not built into the app.
        archive, framework = samples
        _load("prepare_examples", "prepare-examples.py").prepare(dest / "samples", archive, framework)
    manifest = {
        "schema": 2, "name": "RecompKit", "bundle_id": BUNDLE_ID, "version": VERSION, "build": BUILD,
        "sources": [f"src/{p.name}" for p in sources], "include_dirs": ["include", "src"],
        "defines": {}, "optimization": "1", "frameworks": FRAMEWORKS,
        "static_libraries": libs, "resources": resources, "file_sharing": True,
    }
    (dest / "recompkit.json").write_text(json.dumps(manifest, indent=2) + "\n")
    lock = {"toolchain_key": key,
            "files": {p.relative_to(dest).as_posix(): sha(p) for p in sorted(dest.rglob("*")) if p.is_file()}}
    (dest / "selfhost.lock.json").write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    problems = verifier.verify(dest)
    if problems:
        raise ValueError("self-host export failed verification: " + "; ".join(problems[:5]))
    return manifest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("toolchain", type=pathlib.Path, help="staged prebuilt toolchain (see prebuilt-toolchain.py)")
    ap.add_argument("key", help="64-hex identity the toolchain was staged with")
    ap.add_argument("out", type=pathlib.Path, help="new project directory (must not exist)")
    ap.add_argument("--samples-archive", type=pathlib.Path, help="indexed ARM64 libfactor.a; with --samples-framework exports sample projects to samples/")
    ap.add_argument("--samples-framework", type=pathlib.Path, help="built RKFx.framework directory")
    args = ap.parse_args()
    if bool(args.samples_archive) != bool(args.samples_framework):
        ap.error("--samples-archive and --samples-framework must be used together")
    if not re.fullmatch(r"[0-9a-f]{64}", args.key):
        ap.error("key must be a complete SHA-256 identity")
    if args.out.exists() or args.out.is_symlink():
        print(f"prepare-selfhost: refusing to touch existing {args.out}", file=sys.stderr)
        return 2
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rk-selfhost-", dir=args.out.parent) as temp:
        dest = pathlib.Path(temp) / "project"
        dest.mkdir()
        try:
            manifest = assemble(args.toolchain, args.key, dest,
                                (args.samples_archive, args.samples_framework) if args.samples_archive else None)
        except (OSError, ValueError, RecursionError) as exc:
            print(f"prepare-selfhost: {exc}", file=sys.stderr)
            return 2
        dest.rename(args.out)
    print(f"Prepared {args.out}: {len(manifest['sources'])} sources, {len(manifest['static_libraries'])} libraries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
