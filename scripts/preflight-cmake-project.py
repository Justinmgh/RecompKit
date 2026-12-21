#!/usr/bin/env python3
"""Read-only combined compile, source-inventory and link preflight for an iOS app."""
import argparse
import importlib.util
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
MAX_SOURCES = 8192


def load_tool(filename, name):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


compiler = load_tool("manifest-from-compdb.py", "rk_compdb")
linker = load_tool("audit-cmake-link.py", "rk_link_audit")


def read_json(path, limit):
    with pathlib.Path(path).open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"{path}: JSON exceeds {limit} bytes")
    return json.loads(raw)


def source_inventory(target, root, source_root):
    """Check declared compile sources and explicitly listed generated files."""
    sources = target.get("sources")
    groups = target.get("compileGroups", [])
    if not isinstance(sources, list) or len(sources) > MAX_SOURCES:
        raise ValueError("target sources must be a list of at most 8192 entries")
    if not isinstance(groups, list):
        raise ValueError("invalid compileGroups")
    expected = []
    generated = []
    errors = []
    seen = set()
    for entry in sources:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"]:
            raise ValueError("invalid target source entry")
        path = entry["path"]
        if compiler.has_controls(path):
            raise ValueError("invalid control character in source path")
        compiled = "compileGroupIndex" in entry
        if compiled:
            index = entry["compileGroupIndex"]
            if type(index) is not int or not 0 <= index < len(groups):
                raise ValueError("invalid compileGroupIndex")
        if "isGenerated" in entry and type(entry["isGenerated"]) is not bool:
            raise ValueError("isGenerated must be boolean")
        is_generated = entry.get("isGenerated", False)
        if not (compiled or is_generated):
            continue
        rel = None
        try:
            # Uses the converter's exact path policy (including symlink rejection).
            rel = compiler.relative(root, source_root, path)
        except (OSError, ValueError) as error:
            errors.append({"path": path, "error": str(error)})
        if is_generated:
            generated.append({"path": path, "project_path": rel, "available": rel is not None,
                              "compiled": compiled})
        if compiled and rel is not None:
            if rel in seen:
                errors.append({"path": path, "error": "duplicate compiled source"})
            else:
                expected.append(rel)
                seen.add(rel)
    return {"compiled_sources": expected, "generated_inputs": generated, "errors": errors}


def preflight(root, entries, target, *, source_root=None, name, bundle_id,
              frameworks=("UIKit", "Foundation"), libraries=(), exclude=(),
              library_targets=(), per_target_settings=False, resources=(), target_deps=(),
              library_target_jsons=None, system_libraries=(), weak_frameworks=()):
    root = pathlib.Path(root).resolve(strict=True)
    source_root = pathlib.Path(source_root or root).resolve(strict=True)
    if not root.is_dir() or not source_root.is_dir():
        raise ValueError("project root and CMake source root must be directories")
    if source_root != root and root not in source_root.parents:
        raise ValueError("CMake source root must be inside the portable project root")
    link_report = linker.audit(target)
    inventory = source_inventory(target, root, source_root)
    # Use the same options and validation as the actual converter.
    options = dict(exclude=exclude, library_targets=library_targets,
                   per_target_settings=per_target_settings, resources=resources,
                   target_deps=target_deps, system_libraries=system_libraries, weak_frameworks=weak_frameworks)
    compile_report = compiler.audit(root, entries, name, bundle_id,
                                    frameworks, libraries, **options)
    # Optional File API records let us cross-check dependency archive source
    # sets instead of relying exclusively on user-supplied glob assignments.
    library_inventories = {}
    for group_name, library_target in (library_target_jsons or {}).items():
        if not isinstance(library_target, dict) or library_target.get("type") != "STATIC_LIBRARY":
            raise ValueError(f"{group_name}: expected STATIC_LIBRARY CMake target")
        library_inventories[group_name] = source_inventory(library_target, root, source_root)
    comparison = None
    library_comparison = None
    if compile_report["compatible"]:
        manifest = compiler.convert(root, entries, name, bundle_id, frameworks,
                                    libraries, **options)
        expected = set(inventory["compiled_sources"])
        actual = set(manifest["sources"])
        comparison = {
            "missing_from_app_manifest": sorted(expected - actual),
            "extra_in_app_manifest": sorted(actual - expected),
            "library_targets_requiring_separate_review": [
                {"name": group["name"], "source_count": len(group["sources"])}
                for group in manifest.get("library_targets", [])
            ],
        }
        actual_groups = {group["name"]: set(group["sources"])
                         for group in manifest.get("library_targets", [])}
        library_comparison = {
            "unverified_groups": sorted(set(actual_groups) - set(library_inventories)),
            "unknown_groups": sorted(set(library_inventories) - set(actual_groups)),
            "checked_groups": [],
        }
        for group_name in sorted(set(actual_groups) & set(library_inventories)):
            expected_group = set(library_inventories[group_name]["compiled_sources"])
            actual_group = actual_groups[group_name]
            library_comparison["checked_groups"].append({
                "name": group_name,
                "missing_from_library_manifest": sorted(expected_group - actual_group),
                "extra_in_library_manifest": sorted(actual_group - expected_group),
            })
        comparison["library_targets_requiring_separate_review"] = [
            group for group in comparison["library_targets_requiring_separate_review"]
            if group["name"] not in library_inventories]
    library_errors = any(inv["errors"] for inv in library_inventories.values())
    library_mismatch = library_comparison is not None and (
        bool(library_comparison["unknown_groups"]) or any(
            row["missing_from_library_manifest"] or row["extra_in_library_manifest"]
            for row in library_comparison["checked_groups"]))
    blocked = (library_errors or library_mismatch or not compile_report["compatible"] or bool(inventory["errors"])
               or (comparison is not None and
                   bool(comparison["missing_from_app_manifest"] or comparison["extra_in_app_manifest"])))
    return {
        "schema": 1,
        "status": "blocked" if blocked else "needs_link_and_device_review",
        "compile": compile_report,
        "source_inventory": inventory,
        "app_source_comparison": comparison,
        "library_source_inventories": library_inventories,
        "library_source_comparison": library_comparison,
        "link": link_report,
        "limitations": [
            "The supplied executable target and compile database must come from the same configuration.",
            "Only the selected executable and explicitly supplied static-library targets are cross-checked; other dependencies and dependency relationships require separate review.",
            "Generated inputs not listed in the target JSON, including indirect headers, are not enumerated.",
            "A present generated file is not proof of freshness or correctness.",
            "Link inputs, resource contents, SDK symbols, signing and device behavior are not established.",
            "No manifest was emitted and no CMake or compiler command was run.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_root", type=pathlib.Path)
    parser.add_argument("compile_database", type=pathlib.Path)
    parser.add_argument("target_json", type=pathlib.Path)
    parser.add_argument("--cmake-source-root", type=pathlib.Path)
    parser.add_argument("--name", required=True)
    parser.add_argument("--bundle-id", required=True)
    parser.add_argument("--framework", action="append")
    parser.add_argument("--static-library", action="append", default=[])
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--library-target", action="append", default=[])
    parser.add_argument("--library-target-json", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--target-deps", action="append", default=[])
    parser.add_argument("--per-target-settings", action="store_true")
    parser.add_argument("--resource", action="append", default=[])
    parser.add_argument("--system-library", action="append", default=[])
    parser.add_argument("--weak-framework", action="append", default=[])
    args = parser.parse_args()
    try:
        db = args.compile_database
        if db.is_dir():
            db = db / "compile_commands.json"
        library_target_jsons = {}
        if len(args.library_target_json) > 32:
            raise ValueError("at most 32 library target JSON files")
        for mapping in args.library_target_json:
            name, sep, path = mapping.partition("=")
            if not sep or not name or not path or name in library_target_jsons:
                raise ValueError("library target JSON requires a unique NAME=PATH")
            library_target_jsons[name] = read_json(path, linker.MAX_BYTES)
        report = preflight(
            args.project_root, read_json(db, compiler.MAX_DATABASE_BYTES),
            read_json(args.target_json, linker.MAX_BYTES),
            source_root=args.cmake_source_root, name=args.name, bundle_id=args.bundle_id,
            frameworks=args.framework if args.framework is not None else ["UIKit", "Foundation"],
            libraries=args.static_library, exclude=args.exclude,
            library_targets=args.library_target, target_deps=args.target_deps,
            per_target_settings=args.per_target_settings, resources=args.resource,
            library_target_jsons=library_target_jsons,
            system_libraries=args.system_library, weak_frameworks=args.weak_framework)
        print(json.dumps(report, indent=2, ensure_ascii=True))
        return 2 if report["status"] == "blocked" else 0
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        print(f"Project preflight refused: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
