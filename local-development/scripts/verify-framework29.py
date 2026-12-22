#!/usr/bin/env python3
"""Verify RecompKit framework report and optionally exact exported ZIP; does not prove device launch."""
import argparse, hashlib, json, pathlib, plistlib, re, sys, zipfile

def verify(report, artifact=None):
    if report.get("status")!="passed_project_build" or report.get("product_type")!="framework":
        raise ValueError("framework build did not complete")
    manifest=report.get("manifest",{})
    name=manifest.get("name")
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}",name):
        raise ValueError("invalid product name")
    expected=f"@rpath/{name}.framework/{name}"
    info=report.get("framework",{})
    if info.get("install_name")!=expected or info.get("signed") is not True:
        raise ValueError("wrong install name or missing signature command")
    if type(info.get("minos")) is not int or not 0<info["minos"]<=16*65536:
        raise ValueError("invalid minimum iOS")
    digest=report.get("framework_sha256")
    size=report.get("output_bytes")
    if not isinstance(digest,str) or not re.fullmatch(r"[0-9a-f]{64}",digest) or type(size) is not int or size<=0:
        raise ValueError("invalid ZIP hash or output size")
    rows=report.get("steps",[])
    required=["Link project ARM64 framework","Validate project framework","Package project framework ZIP"]
    if [r.get("name") for r in rows[-3:]]!=required or any(r.get("exit_code")!=0 for r in rows[-3:]):
        raise ValueError("missing successful framework stages")
    if artifact is not None:
        p=pathlib.Path(artifact)
        if p.stat().st_size!=size:raise ValueError("ZIP size mismatch")
        with p.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=digest:raise ValueError("ZIP hash mismatch")
        with zipfile.ZipFile(p) as z:
            binary=f"{name}.framework/{name}";plist=f"{name}.framework/Info.plist"
            if sorted(z.namelist())!=sorted([binary,plist]):raise ValueError("unexpected ZIP layout")
            if z.getinfo(plist).file_size>65536:raise ValueError("oversized plist")
            d=plistlib.loads(z.read(plist))
            if d.get("CFBundleExecutable")!=name or d.get("CFBundlePackageType")!="FMWK":raise ValueError("wrong plist")
            if z.testzip() is not None:raise ValueError("ZIP CRC mismatch")
    return {"accepted":True,"artifact_checked":artifact is not None,"launch_verified":False,"name":name}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("report",type=pathlib.Path);p.add_argument("--artifact",type=pathlib.Path)
    a=p.parse_args()
    try:
        if a.report.stat().st_size>16*1024*1024:raise ValueError("report exceeds limit")
        print(json.dumps(verify(json.loads(a.report.read_text()),a.artifact),indent=2))
    except (ValueError,OSError,TypeError,KeyError,AttributeError,zipfile.BadZipFile) as exc:
        print(f"Verification refused: {exc}",file=sys.stderr);return 2
    return 0
if __name__=="__main__":raise SystemExit(main())
