#!/usr/bin/env python3
"""Package a reviewed CMake File API candidate for RecompKit, without configuring or compiling."""
import argparse
import importlib.util
import json
import pathlib
import tempfile
import zipfile
import sys
import os

HERE = pathlib.Path(__file__).resolve().parent
def load(name):
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
cmake = load("cmake-to-recompkit")
portable = load("export-portable-project")
MAX_ZIP = 16 * 1024 * 1024

def package(root, destination, candidate, *, reviewed_link=False, extra=(), checker=None, generated_spec=None):
    if not reviewed_link:
        raise ValueError("Review candidate link settings first; explicit approval required")
    root = pathlib.Path(root).resolve(strict=True)
    destination = pathlib.Path(destination)
    parent = destination.parent.resolve(strict=True)
    if parent == root or root in parent.parents:
        raise ValueError("output must be outside source tree")
    if destination.exists() or destination.is_symlink() or destination.suffix.lower() != ".zip":
        raise ValueError("choose a new .zip file")
    manifest_data = dict(candidate["manifest"])
    if generated_spec == "generated-spec.json":manifest_data["generated_spec"] = generated_spec
    manifest = cmake.compiler.serialize_manifest(manifest_data).encode("utf-8")
    # Staging and publication never change the original source or an existing zip.
    with tempfile.TemporaryDirectory(dir=parent, prefix=".rk-package-") as work:
        staging = pathlib.Path(work) / "project"
        lock = portable.export(root, staging, extra, checker, generated_spec, manifest)
        portable.verify(staging, checker)
        files = sorted(p for p in staging.rglob("*") if p.is_file())
        empty = sorted(p for p in staging.rglob("*") if p.is_dir() and not any(p.iterdir()))
        paths = [p.relative_to(staging).as_posix() for p in files] + [p.relative_to(staging).as_posix()+"/" for p in empty]
        if (len(paths)>2048 or sum(p.stat().st_size for p in files)>64*1024*1024 or
            any(p.stat().st_size>8*1024*1024 for p in files) or
            any(len(p)>240 or len(p.rstrip("/").split("/"))>16 or any(c in '*?"<>|' for c in p) for p in paths)):
            raise ValueError("project exceeds small ZIP importer limits; use portable folder import")
        archive = pathlib.Path(work) / "project.zip"
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, allowZip64=False) as z:
            for file in files:
                z.write(file, file.relative_to(staging).as_posix())
            # Preserve empty include/resource directories as stored entries.
            for folder in empty:
                z.writestr(folder.relative_to(staging).as_posix()+"/", b"", compress_type=zipfile.ZIP_STORED)
        if archive.stat().st_size > MAX_ZIP:
            raise ValueError("ZIP exceeds 16 MiB; use portable folder import")
        with zipfile.ZipFile(archive) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP integrity check failed")
        os.link(archive, destination)  # exclusive publication on same filesystem
    return {"status":"packed_for_device_review","file":str(destination),"sources":lock["source_count"],
            "files":len(files),"zip_bytes":destination.stat().st_size,"compatibility":"not_established"}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=pathlib.Path);p.add_argument("codemodel",type=pathlib.Path);p.add_argument("compdb",type=pathlib.Path)
    p.add_argument("--config",required=True);p.add_argument("--app",required=True);p.add_argument("--name",required=True);p.add_argument("--bundle-id",required=True)
    p.add_argument("--source-root",type=pathlib.Path);p.add_argument("--framework",action="append");p.add_argument("--weak-framework",action="append",default=[])
    p.add_argument("--static-library",action="append",default=[]);p.add_argument("--system-library",action="append",default=[]);p.add_argument("--resource",action="append",default=[])
    p.add_argument("--extra",action="append",default=[]);p.add_argument("--archive-checker",type=pathlib.Path);p.add_argument("--generated-spec")
    p.add_argument("--output",type=pathlib.Path);p.add_argument("--reviewed-link",action="store_true")
    a=p.parse_args()
    try:
        candidate=cmake.candidate(a.root,a.codemodel,a.config,a.app,cmake.pre.read_json(a.compdb,cmake.compiler.MAX_DATABASE_BYTES),
            name=a.name,bundle_id=a.bundle_id,source_root=a.source_root,frameworks=a.framework if a.framework is not None else ("UIKit","Foundation"),
            libraries=a.static_library,resources=a.resource,system_libraries=a.system_library,weak_frameworks=a.weak_framework)
        if a.output:
            result=package(a.root,a.output,candidate,reviewed_link=a.reviewed_link,extra=a.extra,checker=a.archive_checker,generated_spec=a.generated_spec)
        else:
            result=candidate
        print(json.dumps(result,indent=2));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError,zipfile.BadZipFile) as e:
        print("CMake package refused: "+str(e),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
