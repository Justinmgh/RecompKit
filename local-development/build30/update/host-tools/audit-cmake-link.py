#!/usr/bin/env python3
"""Inventory a CMake File API codemodel-v2 executable target's linker inputs.

Read JSON only; never execute commands or emit a RecompKit manifest.
"""
import argparse
import json
import pathlib
import re
import shlex
import sys

MAX_BYTES = 8 * 1024 * 1024
MAX_FRAGMENTS = 8192
MAX_TOKENS = 32768
SYSTEM_LIBS = {"System", "objc", "c++"}
FRAMEWORK_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def audit(target, framework=False):
    if not isinstance(target, dict) or target.get("type") != ("SHARED_LIBRARY" if framework else "EXECUTABLE"):
        raise ValueError("expected an explicitly selected SHARED_LIBRARY or EXECUTABLE CMake File API target")
    name = target.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("missing target name")
    link = target.get("link")
    if not isinstance(link, dict) or not isinstance(link.get("commandFragments"), list):
        raise ValueError("missing link.commandFragments")
    fragments = link["commandFragments"]
    if len(fragments) > MAX_FRAGMENTS:
        raise ValueError("too many link fragments")
    tokens = []
    for fragment in fragments:
        if not isinstance(fragment, dict):
            raise ValueError("invalid link fragment")
        value, role = fragment.get("fragment"), fragment.get("role")
        if not isinstance(value, str) or not isinstance(role, str):
            raise ValueError("link fragment and role must be strings")
        if any(ord(c) < 32 and c not in "\t\n\r" for c in value):
            raise ValueError("control character in link fragment")
        tokens.extend((token, role) for token in shlex.split(value, posix=True))
        if len(tokens) > MAX_TOKENS:
            raise ValueError("too many link tokens")

    inputs = []
    review = []
    i = 0

    def add(kind, value, role, reason=None):
        record = {"kind": kind, "value": value, "role": role}
        inputs.append(record)
        if reason:
            review.append({"input_index": len(inputs) - 1, "reason": reason})

    while i < len(tokens):
        token, role = tokens[i]
        i += 1
        if token in ("-framework", "-weak_framework", "-L", "-F", "-l"):
            if i == len(tokens) or tokens[i][0].startswith("-"):
                raise ValueError("missing operand for " + token)
            operand, _ = tokens[i]
            i += 1
        else:
            operand = None
        if token == "-framework":
            if not FRAMEWORK_NAME.fullmatch(operand):
                raise ValueError("invalid framework name")
            add("framework", operand, role, "verify SDK framework or supply embedded framework")
        elif token == "-weak_framework":
            add("weak_framework", operand, role, "weak linking requires explicit support")
        elif token in ("-L", "-F") or (len(token) > 2 and token[:2] in ("-L", "-F")):
            prefix = token[:2]
            add("library_search_path" if prefix == "-L" else "framework_search_path",
                operand if operand is not None else token[2:], role, "resolve actual link input; search paths are not manifest fields")
        elif token == "-l" or (token.startswith("-l") and len(token) > 2):
            lib = operand if operand is not None else token[2:]
            add("system_library" if lib in SYSTEM_LIBS else "named_library", lib, role,
                None if lib in SYSTEM_LIBS else "resolve archive or SDK library; not a built-in linker library")
        elif token.startswith("@"):
            add("response_file", token, role, "response file not expanded; inspect its contents separately")
        elif not token.startswith("-") and token.lower().endswith(".a"):
            add("archive", token, role, "verify indexed ARM64 iOS archive and project-relative location")
        elif not token.startswith("-") and (".framework/" in token or token.endswith(".framework")):
            add("framework_path", token, role, "verify bundle layout, dylib platform and signing")
        elif not token.startswith("-") and token.lower().endswith((".dylib", ".tbd", ".so")):
            add("dynamic_library", token, role, "requires review of SDK stub or dynamic-library packaging")
        else:
            add("unmapped", token, role, "no automatic mapping; inspect linker semantics")

    deps = target.get("dependencies", [])
    if not isinstance(deps, list) or not all(isinstance(d, dict) and isinstance(d.get("id"), str) for d in deps):
        raise ValueError("invalid target dependencies")
    return {
        "schema": 1,
        "target": name,
        "language": link.get("language"),
        "dependency_ids": [d["id"] for d in deps],
        "ordered_inputs": inputs,
        "review_items": review,
        "compatibility": "not_established",
        "limitations": ["File API fragments are not a complete executed link command.",
                        "No paths, archive contents, SDK symbols, resources or signatures were validated.",
                        "Dependency IDs do not establish link order or target types."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target_json", type=pathlib.Path)
    args = parser.parse_args()
    try:
        with args.target_json.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("target JSON exceeds 8 MiB")
        result = audit(json.loads(raw))
        print(json.dumps(result, indent=2, ensure_ascii=True))
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        print(f"Link inventory refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
