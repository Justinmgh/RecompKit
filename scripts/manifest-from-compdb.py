#!/usr/bin/env python3
"""Translate a deliberately small, explicit compile_commands.json subset.
Never executes compile commands; link dependencies must be supplied separately."""
import argparse
import json
import pathlib
import re
import shlex
import sys
import stat
import unicodedata

LANG={'.c':'c','.cc':'c++','.cpp':'c++','.cxx':'c++','.m':'objc','.mm':'objc++'}

def utf16_length(value):
    return len(value.encode('utf-16-le'))//2

def has_controls(value):
    # Foundation's controlCharacterSet includes Cc and Cf. Reject lone
    # surrogates as well; those cannot be represented as valid UTF-8 paths.
    return any(unicodedata.category(c) in ('Cc','Cf','Cs') for c in value)

def relative(root, directory, value, is_dir=False):
    # Walk components before normalizing ".." or following links. Accept
    # system aliases above the root (e.g. /var -> /private/var on macOS)
    # only if they lead to a strict ancestor of the project root.
    raw=directory/value
    if not raw.is_absolute():
        raise ValueError(f'not an absolute input path: {raw}')
    p=pathlib.Path(raw.anchor)
    for i,component in enumerate(raw.parts[1:]):
        if component=='..':
            p=p.parent
            continue
        child=p/component
        mode=child.lstat().st_mode
        if stat.S_ISLNK(mode):
            if p==root or root in p.parents:
                raise ValueError(f'linked project path: {child}')
            destination=child.resolve(strict=True)
            if destination not in root.parents:
                raise ValueError(f'unsupported linked input path: {child}')
            child=destination
            mode=child.stat().st_mode
        need_dir=i+2<len(raw.parts) or is_dir
        if not (stat.S_ISDIR(mode) if need_dir else stat.S_ISREG(mode)):
            raise ValueError(f'not a supported project-relative {"directory" if is_dir else "file"}: {value}')
        p=child
    rel=p.relative_to(root).as_posix()
    if rel=='.' or not (p.is_dir() if is_dir else p.is_file()):
        raise ValueError(f'not a supported project-relative {"directory" if is_dir else "file"}: {value}')
    if has_controls(rel) or utf16_length(rel)>512 or '\\' in rel or ':' in rel:
        raise ValueError(f'invalid project path: {rel}')
    return rel

def serialize_manifest(data):
    # Measure exactly the bytes written by the CLI, including its newline.
    payload=json.dumps(data,indent=2,ensure_ascii=True)+'\n'
    if len(payload.encode('utf-8'))>1024*1024:
        raise ValueError('manifest exceeds 1 MiB')
    return payload

def convert(root, entries, name, bundle_id, frameworks, libraries):
    root=pathlib.Path(root).resolve(strict=True)
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',name) or len(bundle_id)>128 or not re.fullmatch(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+',bundle_id):
        raise ValueError('invalid product name or bundle ID')
    if bundle_id.lower() in ('dev.recompkit.builder','dev.recompkit.localtest'):
        raise ValueError('reserved RecompKit bundle identifier')
    if len(frameworks)>32 or len(libraries)>128:
        raise ValueError('frameworks and static libraries limited to 32 and 128 entries respectively')
    for f in frameworks:
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',f):raise ValueError(f'invalid framework: {f}')
    if not isinstance(entries,list) or not 1<=len(entries)<=512:
        raise ValueError('compile database must contain 1–512 commands')
    sources=[];common=None
    for entry in entries:
        directory=pathlib.Path(entry['directory'])
        if not directory.is_absolute():raise ValueError('command directory must be absolute')
        source=relative(root,directory,entry['file'])
        lang=LANG.get(pathlib.Path(source).suffix.lower())
        if not lang or source in sources:raise ValueError(f'unsupported or duplicate source: {source}')
        sources.append(source)
        argv=entry.get('arguments')
        if argv is None:argv=shlex.split(entry['command'],posix=True)
        if not isinstance(argv,list) or not argv or not all(isinstance(x,str) for x in argv):
            raise ValueError('invalid command arguments')
        if pathlib.Path(argv[0]).name not in ('clang','clang++','cc','c++'):
            raise ValueError('only direct compiler commands are supported')
        opts='0';includes=[];defines={};standard=None;arc=False;input_seen=False;c_seen=False
        i=1
        while i<len(argv):
            a=argv[i];i+=1
            if a=='-c':c_seen=True;continue
            if a in ('-MD','-MMD','-MP','-fno-modules'):continue
            if a in ('-o','-MF','-MT','-MQ','-isysroot','-target','--target','-arch'):
                if i>=len(argv):raise ValueError(f'missing value for {a}')
                value=argv[i];i+=1
                if a in ('-target','--target') and value!='arm64-apple-ios16.0':raise ValueError('incompatible target')
                if a=='-arch' and value!='arm64':raise ValueError('incompatible architecture')
                if a=='-isysroot' and not re.fullmatch(r'iPhoneOS[0-9.]*\.sdk',pathlib.Path(value).name):raise ValueError('not an iPhoneOS SDK')
                continue
            if a=='-miphoneos-version-min=16.0':continue
            if a.startswith('-std='):standard=a[5:];continue
            if a=='-fobjc-arc':arc=True;continue
            if a in ('-O','-O0','-O1','-O2','-O3','-Os','-Oz'):opts=a[2:] or '1';continue
            if a in ('-I','-D'):
                if i>=len(argv):raise ValueError(f'missing value for {a}')
                a+=argv[i];i+=1
            if a.startswith('-I') and len(a)>2:
                includes.append(relative(root,directory,a[2:],True))
                if len(includes)>128:raise ValueError('up to 128 include directories are supported')
                continue
            if a.startswith('-D') and len(a)>2:
                key,sep,value=a[2:].partition('=')
                if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,127}',key) or key in defines:
                    raise ValueError(f'invalid or duplicate define: {key}')
                if has_controls(value) or utf16_length(value)>1024:
                    raise ValueError(f'invalid macro value: {key}')
                defines[key]=value if sep else '1'
                if len(defines)>128:raise ValueError('up to 128 macros are supported')
                continue
            if not a.startswith('-') and not input_seen and relative(root,directory,a)==source:
                input_seen=True;continue
            raise ValueError(f'unsupported argument in {source}: {a}')
        if not c_seen or not input_seen:raise ValueError(f'not a single compile command: {source}')
        required={'c':'c17','c++':'c++20','objc':None,'objc++':'c++20'}[lang]
        if standard!=required or arc!=(lang in ('objc','objc++')):
            raise ValueError(f'{source}: require explicit matching language standard and Objective-C ARC settings')
        settings=(opts,includes,defines)
        if common is not None and settings!=common:
            raise ValueError(f'{source}: per-file optimization/includes/defines differ; manifest v1 requires common settings')
        common=settings
    libs=[relative(root,root,lib) for lib in libraries]
    if any(pathlib.Path(lib).suffix.lower()!='.a' for lib in libs):raise ValueError('static library must end in .a')
    data=dict(schema=1,name=name,bundle_id=bundle_id,version='1.0',build='1',sources=sources,
                optimization=common[0],include_dirs=common[1],defines=common[2],
                frameworks=frameworks,static_libraries=libs)
    serialize_manifest(data)
    return data

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_root',type=pathlib.Path)
    parser.add_argument('compile_database',type=pathlib.Path)
    parser.add_argument('--name',required=True)
    parser.add_argument('--bundle-id',required=True)
    parser.add_argument('--framework',action='append')
    parser.add_argument('--static-library',action='append',default=[])
    args=parser.parse_args()
    try:
        entries=json.loads(args.compile_database.read_text())
        data=convert(args.project_root,entries,args.name,args.bundle_id,args.framework or ['UIKit','Foundation'],args.static_library)
    except (OSError,ValueError,TypeError,KeyError) as e:
        print(f'Manifest conversion refused: {e}',file=sys.stderr);return 2
    sys.stdout.write(serialize_manifest(data));return 0

if __name__=='__main__':raise SystemExit(main())
