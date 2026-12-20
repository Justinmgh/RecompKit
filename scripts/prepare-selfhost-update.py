#!/usr/bin/env python3
"""Create a fresh self-host project from a verified old export and this checkout.

No compiler, SDK or cloud service is used. The existing LLVM archives and
headers are copied unchanged. Use a distinct bundle identifier for side-by-side
device validation. The original export is never edited.
"""
import argparse
import importlib.util
import json
import pathlib
import re
import shutil
import stat
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("verify_selfhost", ROOT / "scripts/verify-selfhost.py")
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


def check(project):
    if project.is_symlink() or not project.is_dir():
        raise ValueError("not a regular project directory")
    for p in project.rglob("*"):
        mode = p.lstat().st_mode
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError(f"unsupported file type: {p.relative_to(project)}")
    problems = verifier.verify(project)
    if problems:
        raise ValueError("project verification failed: " + "; ".join(problems[:5]))


def update(original, out, *, version, build, bundle_id):
    original, out = pathlib.Path(original), pathlib.Path(out)
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", version) or len(version)>20:
        raise ValueError("invalid version")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", build):
        raise ValueError("invalid build")
    if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle_id) or len(bundle_id)>128:
        raise ValueError("invalid bundle ID")
    if bundle_id.lower() in ("dev.recompkit.builder", "dev.recompkit.localtest"):
        raise ValueError("reserved bundle ID")
    if out.exists() or out.is_symlink():
        raise ValueError("output must not exist")
    if original.resolve() in out.resolve().parents:
        raise ValueError("output must be outside original project")
    check(original)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".rk-update-", dir=out.parent) as temp:
        dest=pathlib.Path(temp)/"project"
        shutil.copytree(original,dest,symlinks=True)
        check(dest)  # Verify copied original before replacing source or lock.
        manifest=json.loads((dest/"recompkit.json").read_text())
        old_lock=json.loads((dest/"selfhost.lock.json").read_text())
        if manifest.get("name")!="RecompKit" or [*manifest["include_dirs"]]!=["include","src"]:
            raise ValueError("not a standard RecompKit self-host export")
        if bundle_id.lower()==manifest["bundle_id"].lower():
            raise ValueError("choose a distinct bundle ID for the upgrade")
        if any(not p.startswith("src/") for p in manifest["sources"]):
            raise ValueError("unexpected source layout")
        shutil.rmtree(dest/"src")
        (dest/"src").mkdir()
        sources=[]
        for p in sorted((ROOT/"src").iterdir()):
            if p.suffix not in (".c",".m",".h"):
                continue
            if p.is_symlink() or not p.is_file():
                raise ValueError(f"invalid checkout source: {p.name}")
            shutil.copyfile(p,dest/"src"/p.name)
            if p.suffix in (".c",".m"):sources.append("src/"+p.name)
        if not sources:raise ValueError("no source files")
        manifest.update(version=version,build=build,bundle_id=bundle_id,sources=sources)
        (dest/"recompkit.json").write_text(json.dumps(manifest,indent=2)+"\n")
        # Carry forward hashes of every immutable original file; rehash only new
        # source files and the manifest. Final verification detects changed archives.
        hashes={name:digest for name,digest in old_lock["files"].items()
                if not name.startswith("src/") and name!="recompkit.json"}
        hashes.update({"src/"+p.name:verifier.sha(p) for p in (dest/"src").iterdir()})
        hashes["recompkit.json"]=verifier.sha(dest/"recompkit.json")
        old_lock["files"]=hashes
        (dest/"selfhost.lock.json").write_text(json.dumps(old_lock,indent=2,sort_keys=True)+"\n")
        check(dest)
        if out.exists() or out.is_symlink():raise ValueError("output already exists")
        dest.rename(out)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original",type=pathlib.Path)
    parser.add_argument("out",type=pathlib.Path)
    parser.add_argument("--version",required=True)
    parser.add_argument("--build",required=True)
    parser.add_argument("--bundle-id",required=True)
    args=parser.parse_args()
    try:
        manifest=update(args.original,args.out,version=args.version,build=args.build,bundle_id=args.bundle_id)
    except (OSError,ValueError,TypeError,KeyError,RecursionError) as exc:
        print(f"prepare-selfhost-update: {exc}",file=sys.stderr)
        return 2
    print(f"Prepared {args.out}: {len(manifest['sources'])} sources, {len(manifest['static_libraries'])} unchanged libraries.")
    return 0


if __name__=="__main__":
    sys.exit(main())
