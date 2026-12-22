#!/usr/bin/env python3
"""Plan, export and verify a bounded, manifest-driven RecompKit project."""
import argparse
import hashlib
import importlib.util
import json
import pathlib
import stat
import subprocess
import sys

MANIFEST = "recompkit.json"
LOCK = "portable.lock.json"
MAX_JSON = 1 << 20
MAX_LOCK = 16 << 20
MAX_FILES = 16384
MAX_DIRS = 8192
MAX_BYTES = 2 << 30
MAX_DEPTH = 32
SOURCE_EXT = {".c", ".cc", ".cpp", ".cxx", ".m", ".mm"}
PRIVATE_EXT = {".p12", ".pfx", ".mobileprovision", ".pem", ".key"}
CHUNK = 1 << 20


def parse_rel(path):
    if not isinstance(path, str) or not path or len(path) > 512:
        raise ValueError("invalid project path")
    bits = path.split("/")
    if len(bits) > MAX_DEPTH or any(
        not bit or bit.startswith(".") or bit.endswith((" ", "."))
        or bit != bit.strip() or ":" in bit or "\\" in bit
        or not bit.isascii() or any(ord(c) < 32 or ord(c) >= 127 for c in bit)
        or bit.lower().endswith(".sdk") or pathlib.PurePosixPath(bit).suffix.lower() in PRIVATE_EXT
        for bit in bits
    ):
        raise ValueError(f"non-portable or sensitive path: {path!r}")
    if bits[0].lower() == LOCK.lower():
        raise ValueError("reserved lock path")
    return bits


def root_directory(path):
    path = pathlib.Path(path)
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"not a regular project directory: {path}")
    return path.resolve(strict=True)


def safe_path(root, relative):
    current = root
    for bit in parse_rel(relative):
        current = current / bit
        mode = current.lstat().st_mode
        if stat.S_ISLNK(mode) or not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise ValueError(f"not a regular file/directory: {relative}")
    return current


def bounded_json(path, limit):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"not a regular JSON file: {path}")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"JSON exceeds size limit: {path}")
    return json.loads(raw)


def list_field(record, key, limit):
    values = record.get(key, [])
    if not isinstance(values, list) or len(values) > limit or not all(isinstance(v, str) for v in values):
        raise ValueError(f"invalid manifest field: {key}")
    return values


def manifest_inputs(manifest):
    if not isinstance(manifest, dict) or type(manifest.get("schema")) is not int or manifest["schema"] not in (1, 2):
        raise ValueError("expected RecompKit manifest schema 1 or 2")
    if any(k in manifest for k in ("workspace_targets","workspace_links","workspace_runtime")):
        raise ValueError("workspace export requires the complete module tree; this single-product exporter refuses it")
    product = manifest.get("product_type", "app")
    if product not in ("app", "static_library", "framework"):
        raise ValueError("invalid product type")
    groups = manifest.get("library_targets", [])
    if not isinstance(groups, list) or len(groups) > 32 or not all(isinstance(t, dict) for t in groups):
        raise ValueError("invalid library targets")
    sources = list_field(manifest, "sources", 2048)[:]
    includes = list_field(manifest, "include_dirs", 128)[:]
    for group in groups:
        sources.extend(list_field(group, "sources", 512))
        includes.extend(list_field(group, "include_dirs", 128))
    if not sources or len(sources) > (512 if product == "static_library" else 2048) or len(set(sources)) != len(sources):
        raise ValueError("invalid combined source set")
    if any(pathlib.PurePosixPath(p).suffix.lower() not in SOURCE_EXT for p in sources):
        raise ValueError("unsupported source suffix")
    archives = list_field(manifest, "static_libraries", 256 if manifest["schema"] == 2 else 128)
    if len(archives) != len(set(archives)) or any(not p.lower().endswith(".a") for p in archives):
        raise ValueError("invalid static library set")
    frameworks = list_field(manifest, "embedded_frameworks", 16)
    if any(not p.endswith(".framework") for p in frameworks):
        raise ValueError("invalid embedded framework path")
    resources = list_field(manifest, "resources", 64)
    if product == "static_library" and (groups or archives or frameworks or resources):
        raise ValueError("static library manifest has app-only inputs")
    runtime = list_field(manifest, "runtime_frameworks", 16)
    if len(set(runtime))!=len(runtime) or not set(runtime).issubset(frameworks):
        raise ValueError("runtime-only framework list must be a unique embedded subset")
    if runtime and (product!="app" or manifest["schema"]!=2):
        raise ValueError("runtime-only frameworks require schema 2 app")
    if product=="framework" and (manifest["schema"]!=2 or frameworks or resources or "file_sharing" in manifest):
        raise ValueError("standalone framework requires schema 2 and no app-only inputs")
    if manifest["schema"] == 1 and (frameworks or resources):
        raise ValueError("resources and embedded frameworks require schema 2")
    return sources, includes, archives, frameworks, resources


class Inventory:
    def __init__(self, root):
        self.root = root
        self.files = {}
        self.dirs = set()
        self.normalized = {}
        self.total = 0

    def remember(self, relative):
        key = relative.casefold()
        old = self.normalized.setdefault(key, relative)
        if old != relative:
            raise ValueError(f"case-insensitive path collision: {old} / {relative}")

    def directory(self, relative):
        self.remember(relative)
        if relative not in self.dirs:
            self.dirs.add(relative)
            if len(self.dirs) > MAX_DIRS:
                raise ValueError("too many export directories")

    def add(self, relative, expected=None, recursive=True):
        path = safe_path(self.root, relative)
        bits = parse_rel(relative)
        for i in range(1, len(bits)):
            self.directory("/".join(bits[:i]))
        self.remember(relative)
        if path.is_dir():
            if expected == "file":
                raise ValueError(f"expected regular file: {relative}")
            self.directory(relative)
            if recursive:
                for child in sorted(path.iterdir()):
                    self.add(relative + "/" + child.name)
        else:
            if expected == "dir":
                raise ValueError(f"expected directory: {relative}")
            if relative not in self.files:
                size = path.stat().st_size
                self.files[relative] = size
                self.total += size
                if len(self.files) > MAX_FILES or self.total > MAX_BYTES:
                    raise ValueError("export exceeds file count or byte budget")


def check_archives(root, archives, checker):
    if not archives or checker is None:
        return {}
    checker = pathlib.Path(checker).resolve(strict=True)
    if not checker.is_file():
        raise ValueError("archive checker must be a trusted compiled executable")
    results = {}
    for rel in archives:
        path = safe_path(root, rel)
        proc = subprocess.run([str(checker), str(path)], capture_output=True, text=True, timeout=30)
        value = proc.stdout.strip()
        if proc.returncode or not value.isascii() or not value.isdecimal() or not 1 <= int(value) <= 1000000:
            raise ValueError(f"archive rejected by RecompKit validator: {rel}")
        results[rel] = int(value)
    return results


def generated_inputs(root, spec_rel):
    if spec_rel is None:
        return [], {}
    spec_path = safe_path(root, spec_rel)
    spec_data = bounded_json(spec_path, MAX_JSON)
    if not isinstance(spec_data, dict) or not isinstance(spec_data.get("outputs"), list):
        raise ValueError("invalid generated specification")
    # Use the existing deterministic generator in check-only mode.
    tool = pathlib.Path(__file__).resolve().with_name("prepare-generated.py")
    spec = importlib.util.spec_from_file_location("rk_generated", tool)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    hashes = module.prepare(root, spec_path, check=True)
    paths = [spec_rel, *hashes]
    for item in spec_data["outputs"]:
        if item.get("op") in ("copy", "configure"):
            paths.append(item["from"])
    return paths, hashes


def plan(root, extra=(), checker=None, generated_spec=None, candidate_manifest=None):
    root = root_directory(root)
    manifest = bounded_json(safe_path(root, MANIFEST), MAX_JSON) if candidate_manifest is None else json.loads(candidate_manifest)
    sources, includes, archives, frameworks, resources = manifest_inputs(manifest)
    if len(extra) > 128:
        raise ValueError("at most 128 explicit extra paths")
    declared = manifest.get("generated_spec")
    if declared is not None:
        if declared != "generated-spec.json" or manifest["schema"] != 2 or (generated_spec and generated_spec != declared):
            raise ValueError("invalid or conflicting generated_spec")
        generated_spec = declared
    gen_paths, gen_hashes = generated_inputs(root, generated_spec)
    if generated_spec and (root/"generated.lock.json").exists():
        locked = bounded_json(safe_path(root,"generated.lock.json"),MAX_JSON)
        if locked != gen_hashes:
            raise ValueError("generated lock differs from rendered inputs")
        gen_paths.append("generated.lock.json")
    inv = Inventory(root)
    if candidate_manifest is None:
        inv.add(MANIFEST, "file")
    else:
        if not isinstance(candidate_manifest, bytes) or not 0 < len(candidate_manifest) <= MAX_JSON:
            raise ValueError("invalid candidate manifest bytes")
        inv.remember(MANIFEST)
        inv.files[MANIFEST] = len(candidate_manifest)
        inv.total = len(candidate_manifest)
    for p in gen_paths:
        inv.add(p, "file")
    forced = list_field(manifest, "forced_includes", 32)
    for target in manifest.get("library_targets", []):
        target_forced = list_field(target, "forced_includes", 32)
        effective = [p.casefold() for p in forced + target_forced]
        if len(effective) > 32 or len(set(effective)) != len(effective):
            raise ValueError("invalid effective forced includes")
        for p in target_forced:
            inv.add(p, "file")
    for p in sources + archives + forced:
        inv.add(p, "file")
    for p in includes + frameworks:
        inv.add(p, "dir")
    for p in resources + list(extra):
        inv.add(p)
    checks = check_archives(root, archives, checker)
    return inv, {"schema": 1, "source_count": len(sources), "files": dict(sorted(inv.files.items())),
                 "directories": sorted(inv.dirs), "total_bytes": inv.total,
                 "archives": {p: checks.get(p) for p in archives},
                 "embedded_frameworks_requiring_review": frameworks,
                 "extra": list(extra), "generated_spec": generated_spec, "generated_hashes": gen_hashes,
                 "compatibility": "not_established"}


def transfer(src, dst=None, limit=MAX_BYTES):
    h = hashlib.sha256()
    total = 0
    with src.open("rb") as source:
        target = dst.open("xb") if dst is not None else None
        try:
            for chunk in iter(lambda: source.read(CHUNK), b""):
                total += len(chunk)
                if total > limit:
                    raise ValueError(f"file grew beyond expected size: {src}")
                h.update(chunk)
                if target:
                    target.write(chunk)
        finally:
            if target:
                target.close()
    return {"bytes": total, "sha256": h.hexdigest()}


def export(root, destination, extra=(), checker=None, generated_spec=None, candidate_manifest=None):
    inv, report = plan(root, extra, checker, generated_spec, candidate_manifest)
    if any(count is None for count in report["archives"].values()):
        raise ValueError("static libraries require --archive-checker")
    destination = pathlib.Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError("destination already exists")
    parent = destination.parent.resolve(strict=True)
    if parent == inv.root or inv.root in parent.parents:
        raise ValueError("export destination must be outside the source project")
    # Exclusive creation; if interrupted no lock is published, so verification fails.
    destination.mkdir()
    for relative in report["directories"]:
        (destination / relative).mkdir(parents=True, exist_ok=True)
    hashes = {}
    for relative, expected in report["files"].items():
        if relative == MANIFEST and candidate_manifest is not None:
            with (destination / relative).open("xb") as stream:
                stream.write(candidate_manifest)
            hashes[relative] = {"bytes": len(candidate_manifest), "sha256": hashlib.sha256(candidate_manifest).hexdigest()}
        else:
            src = safe_path(inv.root, relative)
            hashes[relative] = transfer(src, destination / relative, expected)
        if hashes[relative]["bytes"] != expected:
            raise ValueError(f"source size changed during export: {relative}")
    # Re-plan copied inputs (including archive platform check) before publishing.
    _, copied = plan(destination, extra, checker, generated_spec)
    if copied != report:
        raise ValueError("copied inventory differs from plan")
    lock = {**report, "files": hashes}
    payload = (json.dumps(lock, indent=2, sort_keys=True) + "\n").encode()
    if len(payload) > MAX_LOCK:
        raise ValueError("lock exceeds size limit")
    with (destination / LOCK).open("xb") as stream:
        stream.write(payload)
    return lock


def verify(root, checker=None):
    root = root_directory(root)
    lock = bounded_json(root / LOCK, MAX_LOCK)
    if not isinstance(lock, dict) or lock.get("schema") != 1 or not isinstance(lock.get("files"), dict):
        raise ValueError("invalid portable lock")
    if not isinstance(lock.get("extra"), list) or not all(isinstance(p, str) for p in lock["extra"]):
        raise ValueError("invalid locked extra paths")
    inv, planned = plan(root, lock["extra"], checker, lock.get("generated_spec"))
    # Strictly enumerate the entire export, including unexpected files/directories.
    actual = Inventory(root)
    for child in sorted(root.iterdir()):
        if child.name != LOCK:
            actual.add(child.name)
    if actual.files != inv.files or actual.dirs != inv.dirs:
        raise ValueError("extra, missing or unexpected project paths")
    expect = lock["files"]
    if set(expect) != set(inv.files) or lock.get("directories") != planned["directories"]:
        raise ValueError("lock inventory mismatch")
    for rel, size in inv.files.items():
        if transfer(safe_path(root, rel), limit=size) != expect[rel]:
            raise ValueError(f"hash or size mismatch: {rel}")
    for key in ("source_count", "total_bytes", "embedded_frameworks_requiring_review", "generated_spec", "generated_hashes", "compatibility"):
        if lock.get(key) != planned[key]:
            raise ValueError(f"lock metadata mismatch: {key}")
    archives = lock.get("archives")
    if not isinstance(archives, dict) or set(archives) != set(planned["archives"]) or any(type(n) is not int or n < 1 for n in archives.values()):
        raise ValueError("lock archive inventory mismatch")
    if checker is not None and archives != planned["archives"]:
        raise ValueError("archive check differs from lock")
    return {"status": "verified_contents", "files": len(inv.files), "total_bytes": inv.total,
            "archive_revalidation": "performed" if checker is not None else "not_performed",
            "compatibility": "not_established"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "export", "verify"])
    parser.add_argument("project", type=pathlib.Path)
    parser.add_argument("--destination", type=pathlib.Path)
    parser.add_argument("--extra", action="append", default=[])
    parser.add_argument("--archive-checker", type=pathlib.Path)
    parser.add_argument("--generated-spec", help="project-relative generator spec; check freshness and include dependencies")
    args = parser.parse_args()
    try:
        if args.mode == "export":
            if args.destination is None:
                raise ValueError("export requires --destination")
            result = export(args.project, args.destination, args.extra, args.archive_checker, args.generated_spec)
        elif args.mode == "plan":
            if args.destination is not None:
                raise ValueError("plan does not accept a destination")
            _, result = plan(args.project, args.extra, args.archive_checker, args.generated_spec)
        else:
            if args.extra or args.destination is not None or args.generated_spec is not None:
                raise ValueError("verify uses the recorded extra paths")
            result = verify(args.project, args.archive_checker)
        print(json.dumps(result, indent=2, sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError) as error:
        print(f"Portable project refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
