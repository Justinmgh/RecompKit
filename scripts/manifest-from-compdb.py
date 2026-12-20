#!/usr/bin/env python3
"""Translate a deliberately small, explicit compile_commands.json subset.
Never executes compile commands; link dependencies must be supplied separately."""
import argparse
import fnmatch
import json
import pathlib
import re
import shlex
import sys
import stat
import unicodedata

LANG={'.c':'c','.cc':'c++','.cpp':'c++','.cxx':'c++','.m':'objc','.mm':'objc++'}

DEFAULT_STANDARDS={'c':'c17','c++':'c++20','objc':None,'objc++':'c++20'}
MANIFEST_LANG={'c':'c','c++':'c++','objc':'objective-c','objc++':'objective-c++'}
C_STANDARDS={'c89','c99','c11','c17','gnu89','gnu99','gnu11','gnu17'}
CPP_STANDARDS={'c++11','c++14','c++17','c++20','gnu++11','gnu++14','gnu++17','gnu++20'}

COMPILER=re.compile(r'(?:clang|clang\+\+|cc|c\+\+)(?:-[0-9]+)?')
# Flags deliberately omitted by the manifest subset: debug info, warnings,
# diagnostic formatting, and PIC (the iOS target already uses PIC).
NEUTRAL=re.compile(r'-(?:g[0-3]?|pipe|fPIC|w|Wall|Wextra|Wpedantic|Werror|W[a-z][a-z0-9+-]*(?:=[A-Za-z0-9_,+-]+)?|fcolor-diagnostics|fno-color-diagnostics|fdiagnostics-color(?:=[a-z]+)?)')
SYSTEM_LIBRARIES=frozenset(("z","m","iconv","compression","bz2","resolv","sqlite3"))
MAX_DATABASE_BYTES=64*1024*1024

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

def order_named(names,specs,option):
    """Order archives so every target precedes the targets it depends on (dependents first, stable)."""
    if len(set(names))!=len(names):raise ValueError(f"{option} requires unique inputs")
    deps={n:set() for n in names}
    for spec in specs:
        owner,sep,rest=spec.partition("=")
        wanted=[d for d in rest.split(",") if d]
        if not sep or owner not in deps or not wanted:raise ValueError(f"invalid {option} (unknown input or no dependencies): {spec}")
        for d in wanted:
            if d not in deps:raise ValueError(f"{option} {owner}: unknown dependency {d}")
            if d==owner:raise ValueError(f"target {owner} cannot depend on itself")
            deps[owner].add(d)
    remaining=list(names);order=[]
    while remaining:
        # A target is ready when no remaining target depends on it.
        ready=[n for n in remaining if not any(n in deps[o] for o in remaining if o!=n)]
        if not ready:raise ValueError("cyclic library target dependencies: "+", ".join(remaining))
        order.append(ready[0]);remaining.remove(ready[0])
    return order

def order_targets(grouped,specs):
    by_name={t["name"]:t for t in grouped}
    return [by_name[n] for n in order_named([t["name"] for t in grouped],specs,"--target-deps")]

def convert(root, entries, name, bundle_id, frameworks, libraries, exclude=(), notes=None, library_targets=(), product_type="app", per_target_settings=False, resources=(), target_deps=(), system_libraries=(), archive_deps=()):
    root=pathlib.Path(root).resolve(strict=True)
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',name) or len(bundle_id)>128 or not re.fullmatch(r'[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+',bundle_id):
        raise ValueError('invalid product name or bundle ID')
    if bundle_id.lower() in ('dev.recompkit.builder','dev.recompkit.localtest'):
        raise ValueError('reserved RecompKit bundle identifier')
    if product_type not in ("app","static_library"):raise ValueError("invalid product type")
    if product_type=="static_library" and (frameworks or libraries or library_targets):raise ValueError("static library output cannot have link inputs or targets")
    if system_libraries and (product_type!="app" or any(x not in SYSTEM_LIBRARIES for x in system_libraries) or len(set(system_libraries))!=len(system_libraries)):
        raise ValueError("system libraries require an app and unique supported names")
    if len(library_targets)>32:raise ValueError("at most 32 library targets")
    target_specs=[];target_names=set()
    for spec in library_targets:
        name_part,sep,pattern=spec.partition("=")
        if not sep or not pattern or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}",name_part) or name_part.lower() in target_names:
            raise ValueError(f"invalid or duplicate library target: {spec}")
        target_names.add(name_part.lower());target_specs.append((name_part,pattern))
    if len(frameworks)>32 or len(libraries)>256:
        raise ValueError('frameworks and static libraries limited to 32 and 256 entries respectively')
    for f in frameworks:
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}',f):raise ValueError(f'invalid framework: {f}')
    if not isinstance(entries,list) or not all(isinstance(e,dict) for e in entries):
        raise ValueError('compile database must be a list of objects')
    notes=notes if notes is not None else []
    sources=[];seen=set();common=None;skipped=0;per_source={};source_standards={}
    for entry in entries:
        if not isinstance(entry.get('directory'),str) or not isinstance(entry.get('file'),str):
            raise ValueError('each command needs string directory and file')
        directory=pathlib.Path(entry['directory'])
        if not directory.is_absolute():raise ValueError('command directory must be absolute')
        source=relative(root,directory,entry['file'])
        if any(fnmatch.fnmatchcase(source,pattern) for pattern in exclude):skipped+=1;continue
        lang=LANG.get(pathlib.Path(source).suffix.lower())
        if not lang or source in seen:raise ValueError(f'unsupported or duplicate source: {source}')
        sources.append(source);seen.add(source)
        if len(sources)>(512 if product_type=="static_library" else 2048):raise ValueError("source limit exceeded after exclusions")
        argv=entry.get('arguments')
        if argv is None:argv=shlex.split(entry['command'],posix=True)
        if not isinstance(argv,list) or not argv or not all(isinstance(x,str) for x in argv):
            raise ValueError('invalid command arguments')
        argv=expand_response_files(root,directory,argv)
        if not COMPILER.fullmatch(pathlib.Path(argv[0]).name):
            raise ValueError('only direct compiler commands are supported')
        opts='0';includes=[];system=[];defines={};forced=[];fp="default";visibility="default";standard=None;arc=False;input_seen=False;c_seen=False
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
            if a in ('-miphoneos-version-min=16.0','-mios-version-min=16.0'):continue
            if a.startswith('@'):raise ValueError(f'unexpanded response file: {a}')
            if NEUTRAL.fullmatch(a):continue
            if a.startswith('-std='):
                standard=a[5:]
                continue
            if a=='-fobjc-arc':arc=True;continue
            if a in ('-O','-O0','-O1','-O2','-O3','-Os','-Oz'):opts=a[2:] or '1';continue
            if a=='-include':
                if i>=len(argv):raise ValueError('missing value for -include')
                forced.append(relative(root,directory,argv[i]));i+=1
                if len(forced)>64:raise ValueError('up to 64 forced includes are supported')
                continue
            if a.startswith('-fvisibility='):
                visibility=a.partition('=')[2]
                if visibility not in ('default','hidden'):raise ValueError('unsupported symbol visibility')
                continue
            if a.startswith('-ffp-contract='):
                fp=a.partition('=')[2]
                if fp not in ('off','on','fast'):raise ValueError('unsupported floating-point contraction mode')
                continue
            if a in ('-I','-D','-isystem'):
                if i>=len(argv):raise ValueError(f'missing value for {a}')
                a+=argv[i];i+=1
            if a.startswith('-I') and len(a)>2:
                includes.append(relative(root,directory,a[2:],True))
                if len(includes)>128:raise ValueError('up to 128 include directories are supported')
                continue
            if a.startswith('-isystem') and len(a)>8:
                directory_path=relative(root,directory,a[8:],True)
                if directory_path not in system:system.append(directory_path)
                if len(system)>128:raise ValueError('up to 128 system include directories are supported')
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
        valid_standards=CPP_STANDARDS if lang in ('c++','objc++') else C_STANDARDS
        if (standard not in valid_standards and not (lang=='objc' and standard is None)) or arc!=(lang in ('objc','objc++')):
            raise ValueError(f'{source}: require supported explicit language standard and Objective-C ARC settings')
        source_standards[source]=(MANIFEST_LANG[lang],standard if standard!=DEFAULT_STANDARDS[lang] else 'default')
        settings=(opts,includes,defines,forced,fp,system,visibility)
        per_source[source]=settings
        if per_target_settings:continue
        if common is not None and settings!=common:
            raise ValueError(f'{source}: per-file compile settings differ; manifest v1 requires common settings (use --per-target-settings with --library-target for schema 2)')
        common=settings
    if not sources:raise ValueError('no sources remain after exclusions' if skipped else 'compile database must contain commands')
    libs=[relative(root,root,lib) for lib in libraries]
    if any(pathlib.Path(lib).suffix.lower()!='.a' for lib in libs):raise ValueError('static library must end in .a')
    if archive_deps:libs=order_named(libs,archive_deps,"--archive-deps")
    grouped=[dict(name=n,sources=[]) for n,_ in target_specs];app_sources=[]
    for source in sources:
        matches=[i for i,(_,pattern) in enumerate(target_specs) if fnmatch.fnmatchcase(source,pattern)]
        if len(matches)>1:raise ValueError(f"source matches multiple library targets: {source}")
        if matches:grouped[matches[0]]["sources"].append(source)
        else:app_sources.append(source)
    if not app_sources:raise ValueError("no main product sources remain")
    if any(not t["sources"] or len(t["sources"])>512 for t in grouped):raise ValueError("each library target must contain 1–512 sources")
    # Larger archive sets require schema 2; retain schema 1 for legacy projects.
    schema=2 if len(libs)>128 else 1
    def standards_for(group_sources,label):
        standards={}
        for source in group_sources:
            language,standard=source_standards[source]
            if language in standards and standards[language]!=standard:
                raise ValueError(f'{source}: language standards differ within {label}')
            standards[language]=standard
        return standards
    common_standards=standards_for(app_sources if per_target_settings else sources,"the app" if per_target_settings else "the project")
    if per_target_settings:
        if not grouped:raise ValueError("--per-target-settings requires --library-target")
        def group_settings(group_sources,label):
            found=per_source[group_sources[0]]
            for source in group_sources:
                if per_source[source]!=found:
                    raise ValueError(f'{source}: compile settings differ within {label}')
            return found
        common=group_settings(app_sources,"the app")
        for target in grouped:
            opts,incs,defs,forced,fp,system,visibility=group_settings(target["sources"],"library target "+target["name"])
            # Schema 2 targets extend the app include list and override or add defines only.
            if incs[:len(common[1])]!=common[1]:
                raise ValueError(f'library target {target["name"]}: include directories must start with the app include directories')
            if any(k not in defs for k in common[2]):
                raise ValueError(f'library target {target["name"]}: cannot drop an app-level define')
            extra_inc=incs[len(common[1]):]
            extra_def={k:v for k,v in defs.items() if common[2].get(k)!=v}
            if forced[:len(common[3])]!=common[3]:
                raise ValueError(f'library target {target["name"]}: forced includes must start with the app forced includes')
            if forced[len(common[3]):]:target["forced_includes"]=forced[len(common[3]):]
            if fp!=common[4]:target["fp_contract"]=fp
            if system[:len(common[5])]!=common[5]:
                raise ValueError(f'library target {target["name"]}: system include directories must start with the app system include directories')
            if system[len(common[5]):]:target["system_include_dirs"]=system[len(common[5]):]
            if visibility!=common[6]:target["visibility"]=visibility
            local_standards=standards_for(target["sources"],"library target "+target["name"])
            override={lang:std for lang,std in local_standards.items() if std!=common_standards.get(lang,"default")}
            if override:target["language_standards"]=override
            if opts!=common[0]:target["optimization"]=opts
            if extra_inc:target["include_dirs"]=extra_inc
            if extra_def:target["defines"]=extra_def
            if len(set(extra_inc))!=len(extra_inc):raise ValueError("duplicate target include directory")
        schema=2
    data=dict(schema=schema,name=name,bundle_id=bundle_id,version='1.0',build='1',sources=app_sources,
                optimization=common[0],include_dirs=common[1],defines=common[2],
                frameworks=frameworks,static_libraries=libs)
    if common[3]:data.update(schema=2,forced_includes=common[3])
    if common[4]!="default":data.update(schema=2,fp_contract=common[4])
    if common[5]:data.update(schema=2,system_include_dirs=common[5])
    if common[6]!="default":data.update(schema=2,visibility=common[6])
    language_standards={lang:std for lang,std in common_standards.items() if std!="default"}
    if language_standards:data.update(schema=2,language_standards=language_standards)
    if system_libraries:data.update(schema=2,system_libraries=list(system_libraries))
    if target_deps:
        if not grouped:raise ValueError("--target-deps requires --library-target")
        grouped=order_targets(grouped,target_deps)
    if grouped:data["library_targets"]=grouped
    if product_type!="app":data["product_type"]=product_type
    if resources:
        if product_type!='app' or len(resources)>64:raise ValueError('resources require an app with at most 64 entries')
        paths=[]
        for resource in resources:
            path=pathlib.Path(resource)
            if path.is_absolute():raise ValueError('resources must be project-relative')
            raw=path.as_posix()
            if raw!=resource or any(part in ('','.','..') for part in resource.split('/')):
                raise ValueError('invalid resource path')
            rel=relative(root,root,resource,(root/path).is_dir())
            if not rel.isascii() or any(ord(c)<32 or ord(c)>=127 for c in rel):
                raise ValueError('resource paths must be printable ASCII')
            if rel.lower() in [x.lower() for x in paths]:raise ValueError('duplicate resource')
            if rel.split('/')[0].lower() in {'info.plist',name.lower(),'_codesignature','embedded.mobileprovision','sc_info','frameworks'}:
                raise ValueError('reserved resource name')
            paths.append(rel)
        data.update(schema=2,resources=paths)
    serialize_manifest(data)
    return data

def expand_response_files(root,directory,argv):
    """Expand @file arguments (one level, POSIX quoting, no shell expansion)."""
    out=[argv[0]]
    for a in argv[1:]:
        if not a.startswith('@'):
            out.append(a)
        else:
            if len(a)==1:raise ValueError('empty response file path: @')
            try:
                # The shared path checker inspects each component before
                # resolving links, including links followed by '..'.
                rel=relative(root,directory,a[1:])
                with (root/rel).open('rb') as f:
                    raw=f.read((1<<20)+1)
            except OSError as e:
                raise ValueError(f'cannot read response file {a}: {e}') from e
            except ValueError as e:
                raise ValueError(f'invalid response file {a}: {e}') from e
            if len(raw)>1<<20:raise ValueError(f'response file larger than 1 MiB: {a}')
            try:parts=shlex.split(raw.decode('utf-8'),posix=True)
            except (UnicodeDecodeError,ValueError) as e:raise ValueError(f'unreadable response file {a}: {e}') from e
            if any(x.startswith('@') for x in parts):raise ValueError(f'nested response files are not supported: {a}')
            out.extend(parts)
        if len(out)>4096:raise ValueError('expanded command exceeds 4096 arguments')
    return out

def audit(root, entries, name, bundle_id, frameworks, libraries, exclude=(), library_targets=(), product_type="app", per_target_settings=False, resources=(), target_deps=(), system_libraries=(), archive_deps=()):
    """Collect first blocker per command, then check full-project settings if possible.

    This is read-only diagnostics, not a way to relax the strict converter.
    Link dependencies, generated inputs and packaging still need a separate inventory.
    """
    root=pathlib.Path(root).resolve(strict=True)
    if not isinstance(entries,list):raise ValueError('compile database must be a list of objects')
    if len(entries)>8192:raise ValueError('audit supports up to 8192 compile commands')
    blockers=[];supported=0;skipped=0
    for number,entry in enumerate(entries,1):
        try:
            if not isinstance(entry,dict) or not isinstance(entry.get('directory'),str) or not isinstance(entry.get('file'),str):
                raise ValueError('each command needs string directory and file')
            directory=pathlib.Path(entry['directory'])
            if not directory.is_absolute():raise ValueError('command directory must be absolute')
            source=relative(root,directory,entry['file'])
            if any(fnmatch.fnmatchcase(source,pattern) for pattern in exclude):
                skipped+=1;continue
            # Use precisely the production checker for individual commands. Target
            # assignment and link inputs are checked by the full conversion below.
            convert(root,[entry],name,bundle_id,[],[])
            supported+=1
        except (OSError,ValueError,TypeError,KeyError) as e:
            blockers.append(dict(command=number,file=entry.get('file') if isinstance(entry,dict) and isinstance(entry.get('file'),str) else None,error=str(e)))
    project_error=None;notes=[]
    if not blockers:
        try:
            convert(root,entries,name,bundle_id,frameworks,libraries,exclude,notes,library_targets,product_type,per_target_settings,resources,target_deps,system_libraries,archive_deps)
        except (OSError,ValueError,TypeError,KeyError) as e:
            project_error=str(e)
    return dict(schema=1,commands=len(entries),supported_commands=supported,excluded_commands=skipped,
                command_blockers=blockers,project_checked=not blockers,project_error=project_error,
                compatible=not blockers and project_error is None,notes=notes)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_root',type=pathlib.Path)
    parser.add_argument('compile_database',type=pathlib.Path)
    parser.add_argument('--name',required=True)
    parser.add_argument('--bundle-id',required=True)
    parser.add_argument('--framework',action='append')
    parser.add_argument('--static-library',action='append',default=[])
    parser.add_argument('--archive-deps',action='append',default=[],metavar='PATH=DEP[,DEP]',help='order declared prebuilt archives dependents-first; all paths project-relative')
    parser.add_argument('--system-library',action='append',choices=sorted(SYSTEM_LIBRARIES),default=[])
    parser.epilog='The manifest omits debug information, warning policy, and diagnostic formatting; -isystem is preserved in schema 2.'
    parser.add_argument('--exclude',action='append',default=[],help='glob of project-relative sources to skip (e.g. "tests/*")')
    parser.add_argument('--library-target',action='append',default=[],metavar='NAME=GLOB',help='ordered source archive target; patterns must be disjoint')
    parser.add_argument('--target-deps',action='append',default=[],metavar='NAME=DEP[,DEP]',help='NAME links against DEP archives; emitted order places dependents before dependencies')
    parser.add_argument('--product-type',choices=['app','static_library'],default='app')
    parser.add_argument('--per-target-settings',action='store_true',help='emit manifest schema 2 with optimization/include/define overrides per --library-target')
    parser.add_argument('--audit',action='store_true',help='report first blocker per command and full-project compatibility; no manifest is emitted')
    parser.add_argument("--resource",action="append",default=[],help="project-relative file/directory for schema 2 app packaging")
    args=parser.parse_args()
    try:
        database=args.compile_database
        if database.is_dir():database=database/'compile_commands.json'
        with database.open('rb') as f:
            raw=f.read(MAX_DATABASE_BYTES+1)
        if len(raw)>MAX_DATABASE_BYTES:raise ValueError('compile database exceeds 64 MiB')
        entries=json.loads(raw.decode('utf-8'))
        if args.audit:
            result=audit(args.project_root,entries,args.name,args.bundle_id,args.framework if args.framework is not None else (['UIKit','Foundation'] if args.product_type=='app' else []),args.static_library,args.exclude,args.library_target,args.product_type,args.per_target_settings,args.resource,args.target_deps,args.system_library,args.archive_deps)
            sys.stdout.write(json.dumps(result,indent=2,ensure_ascii=True)+'\n')
            return 0 if result['compatible'] else 2
        notes=[]
        data=convert(args.project_root,entries,args.name,args.bundle_id,args.framework if args.framework is not None else (['UIKit','Foundation'] if args.product_type=='app' else []),args.static_library,args.exclude,notes,args.library_target,args.product_type,args.per_target_settings,args.resource,args.target_deps,args.system_library,args.archive_deps)
        for note in notes:print(f'note: {note}',file=sys.stderr)
    except (OSError,ValueError,TypeError,KeyError) as e:
        print(f'Manifest conversion refused: {e}',file=sys.stderr);return 2
    sys.stdout.write(serialize_manifest(data));return 0

if __name__=='__main__':raise SystemExit(main())
