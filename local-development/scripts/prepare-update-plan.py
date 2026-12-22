#!/usr/bin/env python3
"""Build a declarative, hash-bound self-host update plan from a known base.
No project mutation, copying, execution or signing. Output JSON to stdout."""
import argparse
import hashlib
import json
import pathlib
import re
import stat
import sys

PATH=re.compile(r"src/[A-Za-z0-9_][A-Za-z0-9_.-]*[.](?:h|hpp|c|cc|cpp|m|mm)\Z")
BUILD=re.compile(r"[1-9][0-9]{0,8}\Z")

def read_regular(root,relative,limit):
    root=pathlib.Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError("invalid root directory")
    path=root
    parts=relative.split("/")
    for i,part in enumerate(parts):
        if part in ("",".",".."):raise ValueError("invalid relative path")
        path=path/part
        st=path.lstat()
        if i<len(parts)-1:
            if not stat.S_ISDIR(st.st_mode):raise ValueError("non-directory parent")
        elif not stat.S_ISREG(st.st_mode):raise ValueError("non-regular file")
    with path.open("rb") as f:raw=f.read(limit+1)
    if not raw or len(raw)>limit:raise ValueError("invalid file length")
    return raw

def digest(raw):return hashlib.sha256(raw).hexdigest()

def manifest(root):
    raw=read_regular(root,"recompkit.json",1024*1024)
    d=json.loads(raw)
    if not isinstance(d,dict):raise ValueError("invalid manifest")
    build=d.get("build")
    identity = "18" if isinstance(build,str) and BUILD.fullmatch(build) and int(build)>=18 else build
    if not isinstance(build,str) or not BUILD.fullmatch(build) or d.get("bundle_id")!="dev.recompkit.selfhost"+identity or d.get("name")!="RecompKit"+identity:
        raise ValueError("not a supported self-host manifest identity")
    return raw,build

def plan(base,update,files):
    old,old_build=manifest(base);new,new_build=manifest(update)
    if int(new_build)<=int(old_build):raise ValueError("update must increase build")
    if not 1<=len(files)<=64:raise ValueError("expected 1–64 source changes")
    seen=set();rows=[]
    for relative in files:
        if not isinstance(relative,str) or len(relative)>128 or not PATH.fullmatch(relative) or relative.casefold() in seen:
            raise ValueError("invalid or duplicate source path")
        seen.add(relative.casefold())
        payload=read_regular(update,"replace-src/"+relative.split("/")[1],4*1024*1024)
        src=pathlib.Path(base)/"src"
        if src.is_symlink() or not src.is_dir():raise ValueError("base src must be a real directory")
        try:original=read_regular(base,relative,4*1024*1024)
        except FileNotFoundError:original=None
        rows.append({"path":relative,"sha256":digest(payload),"base_sha256":digest(original) if original is not None else None})
    return {"format":"recompkit-update-v1","base_build":old_build,"base_manifest_sha256":digest(old),"manifest_sha256":digest(new),"files":rows}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("base",type=pathlib.Path);p.add_argument("update",type=pathlib.Path)
    p.add_argument("--file",action="append",required=True)
    a=p.parse_args()
    try:
        print(json.dumps(plan(a.base,a.update,a.file),indent=2))
    except (OSError,ValueError,TypeError,RecursionError) as e:
        print(f"Update plan refused: {e}",file=sys.stderr);return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
