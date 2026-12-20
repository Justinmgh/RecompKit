#!/usr/bin/env python3
"""Static IPA content checks (no signing/device claims): layout, Mach-O, frameworks, resources."""
import argparse, plistlib, re, struct, sys, zipfile

MH_EXECUTE, MH_DYLIB, ARM64 = 2, 6, 0x0100000C


def macho_kind(data):
    if len(data) < 32 or struct.unpack("<I", data[:4])[0] != 0xFEEDFACF:
        return None
    cpu, _, filetype = struct.unpack("<iII", data[4:16])
    return filetype if cpu == ARM64 else None


def verify(path, frameworks=(), resources=(), selfhost=False):
    problems = []
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            return ["corrupt zip member"]
        names = z.namelist()
        if len(names) != len(set(n.lower() for n in names)):
            problems.append("duplicate (case-insensitive) entries")
        for n in names:
            if n.startswith("/") or "\\" in n or ".." in n.split("/") or not n.startswith("Payload/"):
                problems.append(f"unsafe entry: {n}")
        apps = {n.split("/")[1] for n in names if n.count("/") >= 2}
        if len(apps) != 1 or not next(iter(apps), "").endswith(".app"):
            return problems + [f"expected exactly one .app, found {sorted(apps)}"]
        base = f"Payload/{next(iter(apps))}/"
        try:
            plist = plistlib.loads(z.read(base + "Info.plist"))
        except (KeyError, plistlib.InvalidFileException, ValueError):
            return problems + ["missing or invalid Info.plist"]
        exe = plist.get("CFBundleExecutable", "")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", exe) or base + exe not in names:
            problems.append("CFBundleExecutable missing from bundle")
        elif macho_kind(z.read(base + exe)) != MH_EXECUTE:
            problems.append("main executable is not a thin arm64 MH_EXECUTE")
        if plist.get("MinimumOSVersion") != "16.0" or plist.get("CFBundleSupportedPlatforms") != ["iPhoneOS"]:
            problems.append("unexpected MinimumOSVersion or platform")
        for name in frameworks:
            dirp = f"{base}Frameworks/{name}.framework/"
            if dirp + name not in names or dirp + "Info.plist" not in names:
                problems.append(f"framework incomplete: {name}")
            elif macho_kind(z.read(dirp + name)) != MH_DYLIB:
                problems.append(f"framework binary is not a thin arm64 dylib: {name}")
            if any(n.startswith(dirp) and "/_CodeSignature" in n for n in names):
                problems.append(f"framework carries a stale signature: {name}")
        for item in resources:
            if base + item not in names and not any(n.startswith(base + item + "/") for n in names):
                problems.append(f"resource missing: {item}")
        if selfhost:
            for item in ("toolchain/lib/clang/22/include/arm_neon.h", "LICENSE-LLVM.txt", "LICENSE-ios-compiler.txt", "LICENSE-RecompKit.txt"):
                if base + item not in names:
                    problems.append(f"self-host resource missing: {item}")
            if plist.get("UIFileSharingEnabled") is not True:
                problems.append("UIFileSharingEnabled not set")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ipa")
    ap.add_argument("--framework", action="append", default=[])
    ap.add_argument("--resource", action="append", default=[])
    ap.add_argument("--selfhost", action="store_true")
    a = ap.parse_args()
    try:
        problems = verify(a.ipa, a.framework, a.resource, a.selfhost)
    except (OSError, zipfile.BadZipFile) as exc:
        problems = [str(exc)]
    for p in problems:
        print("ipa:", p, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
