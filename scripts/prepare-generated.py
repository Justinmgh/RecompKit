#!/usr/bin/env python3
"""Deterministically produce generated headers/sources before a RecompKit build.

Spec (JSON, project-relative):
  {"schema": 1, "outputs": [
    {"path": "gen/version.h", "op": "write", "content": "#define V 1\\n"},
    {"path": "gen/copy.h", "op": "copy", "from": "templates/copy.h"},
    {"path": "gen/config.h", "op": "configure", "from": "config.h.in", "vars": {"VERSION": "1.2", "HAVE_X": "1"}}
  ]}
`configure` replaces @VAR@ and rewrites `#cmakedefine VAR [value]` (define when VAR is set
to a non-empty value other than 0, else a commented #undef). Unresolved @VAR@ is an error.
Nothing is executed. Outputs are written atomically with LF endings and recorded in
generated.lock.json (sha256). A file that exists but is neither unchanged-from-lock nor
byte-identical to the new content is never overwritten without --force.
"""
import argparse, hashlib, json, os, pathlib, re, sys, tempfile

MAX_OUTPUTS, MAX_BYTES = 256, 8 << 20
LOCK = "generated.lock.json"
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")
VAR = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,127}")


class GenError(ValueError):
    pass


def resolve(root, relative, must_exist):
    if not isinstance(relative, str) or not relative or relative.startswith("/") or "\\" in relative:
        raise GenError(f"invalid path: {relative!r}")
    parts = relative.split("/")
    if any(p in ("", ".", "..") or not NAME.fullmatch(p) for p in parts):
        raise GenError(f"invalid path component in {relative}")
    cur = root
    for part in parts:
        cur = cur / part
        if cur.is_symlink():
            raise GenError(f"symlink in path: {relative}")
    if must_exist and not cur.is_file():
        raise GenError(f"missing input file: {relative}")
    return cur


def render(root, item):
    op = item.get("op")
    if op == "write":
        text = item.get("content")
        if not isinstance(text, str):
            raise GenError("write needs string content")
        data = text.encode("utf-8")
    elif op in ("copy", "configure"):
        src = resolve(root, item.get("from"), True)
        if src.stat().st_size > MAX_BYTES:
            raise GenError(f"input too large: {item['from']}")
        data = src.read_bytes()
        if op == "configure":
            data = configure(data.decode("utf-8"), item.get("vars", {})).encode("utf-8")
    else:
        raise GenError(f"unknown op: {op!r}")
    data = data.replace(b"\r\n", b"\n")
    if len(data) > MAX_BYTES:
        raise GenError(f"output too large: {item['path']}")
    return data


def configure(text, variables):
    if not isinstance(variables, dict) or any(not VAR.fullmatch(k) or not isinstance(v, str) for k, v in variables.items()):
        raise GenError("vars must map identifiers to strings")

    def define(m):
        name, rest = m.group(1), m.group(2).strip()
        value = variables.get(name, "")
        if value in ("", "0"):
            return f"/* #undef {name} */"
        return f"#define {name} {rest}".rstrip() if rest else f"#define {name}"

    text = re.sub(r"^#cmakedefine[ \t]+([A-Za-z_][A-Za-z0-9_]*)[ \t]*(.*)$", define, text, flags=re.M)

    def sub(m):
        if m.group(1) not in variables:
            raise GenError(f"unresolved @{m.group(1)}@")
        return variables[m.group(1)]

    return re.sub(r"@([A-Za-z_][A-Za-z0-9_]*)@", sub, text)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(root, spec_path, check=False, force=False):
    root = pathlib.Path(root).resolve()
    spec = json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or spec.get("schema") != 1 or set(spec) - {"schema", "outputs"}:
        raise GenError("spec must be {schema:1, outputs:[...]}")
    outputs = spec.get("outputs")
    if not isinstance(outputs, list) or not 0 < len(outputs) <= MAX_OUTPUTS:
        raise GenError(f"outputs must list 1-{MAX_OUTPUTS} entries")
    lock_path = root / LOCK
    if lock_path.is_symlink():
        raise GenError("lock file is a symlink")
    lock = json.loads(lock_path.read_text()) if lock_path.exists() else {}
    seen, planned = set(), []
    for item in outputs:
        if not isinstance(item, dict):
            raise GenError("output entries must be objects")
        key = str(item.get("path")).lower()
        if key in seen:
            raise GenError(f"duplicate output: {item.get('path')}")
        seen.add(key)
        target = resolve(root, item.get("path"), False)
        planned.append((item["path"], target, render(root, item)))
    for relative, target, data in planned:
        if target.is_dir():
            raise GenError(f"output is a directory: {relative}")
        if target.exists():
            old = sha(target.read_bytes())
            if check and old != sha(data):
                raise GenError(f"stale generated file: {relative}")
            if old != sha(data) and old != lock.get(relative) and not force:
                raise GenError(f"refusing to overwrite non-generated file: {relative}")
        elif check:
            raise GenError(f"missing generated file: {relative}")
    if check:
        return {rel: sha(data) for rel, _, data in planned}
    for relative, target, data in planned:
        target.parent.mkdir(parents=True, exist_ok=True)
        resolve(root, relative, False)  # re-check after directory creation
        fd, tmp = tempfile.mkstemp(prefix=".rk-gen-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, target)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    result = {rel: sha(data) for rel, _, data in planned}
    fd, tmp = tempfile.mkstemp(prefix=".rk-gen-", dir=root)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, lock_path)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project_root")
    ap.add_argument("spec")
    ap.add_argument("--check", action="store_true", help="verify outputs are present and current; write nothing")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    try:
        result = prepare(args.project_root, args.spec, args.check, args.force)
    except (GenError, OSError, ValueError, UnicodeError) as exc:
        print(f"prepare-generated: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
