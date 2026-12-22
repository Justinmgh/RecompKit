#!/usr/bin/env python3
"""Read a configured CMake File API codemodel-v2 and plan static target imports.
Never configures CMake, runs commands, writes a manifest, or infers linker flags.
"""
import argparse
import json
import pathlib
import re
import sys
import stat

MAX_JSON = 8 * 1024 * 1024
MAX_TARGETS = 256
MAX_SOURCES = 8192
MAX_TOTAL_JSON = 64 * 1024 * 1024
SAFE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
SAFE_FILE = re.compile(r"[A-Za-z0-9_.+-]+\.json")

def read_json(path, budget):
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode):
        raise ValueError(f"not a regular JSON file: {path.name}")
    with path.open("rb") as f:
        data = f.read(min(MAX_JSON, budget[0])+1)
    if len(data)>MAX_JSON or len(data)>budget[0]:
        raise ValueError("File API JSON byte limit exceeded")
    budget[0] -= len(data)
    obj=json.loads(data)
    if not isinstance(obj,dict): raise ValueError("JSON root must be object")
    return obj

def plan(codemodel, config, app, framework=False):
    codemodel=pathlib.Path(codemodel)
    budget=[MAX_TOTAL_JSON]
    model=read_json(codemodel,budget)
    if model.get("kind")!="codemodel" or model.get("version",{}).get("major")!=2:
        raise ValueError("expected codemodel-v2")
    configs=model.get("configurations")
    if not isinstance(configs,list) or len(configs)>64:
        raise ValueError("invalid configurations")
    matches=[c for c in configs if isinstance(c,dict) and c.get("name")==config]
    if len(matches)!=1: raise ValueError("configuration must match exactly once")
    refs=matches[0].get("targets")
    if not isinstance(refs,list) or len(refs)>MAX_TARGETS: raise ValueError("invalid target count")
    ids={}
    for ref in refs:
        if not isinstance(ref,dict): raise ValueError("invalid target reference")
        ident,name,filename=(ref.get(k) for k in ("id","name","jsonFile"))
        if not all(isinstance(s,str) and 0<len(s)<=512 for s in (ident,name,filename)) or not SAFE_FILE.fullmatch(filename):
            raise ValueError("invalid target id, name or JSON filename")
        if ident in ids: raise ValueError("duplicate target id")
        ids[ident]=ref
    roots=[i for i,r in ids.items() if r["name"]==app]
    if len(roots)!=1: raise ValueError("app target must match exactly once")
    root=roots[0]; records={}; visiting=set(); done=set(); ordered=[]; blockers=[]
    def visit(ident):
        if ident in visiting: raise ValueError("cyclic target dependency")
        if ident in done: return
        if ident not in ids: raise ValueError("unresolved dependency id: "+ident)
        visiting.add(ident)
        ref=ids[ident]
        t=read_json(codemodel.parent/ref["jsonFile"],budget)
        if t.get("id")!=ident or t.get("name")!=ref["name"]: raise ValueError("target identity mismatch")
        tname=t["name"]; kind=t.get("type")
        if (ident==root and kind!=("SHARED_LIBRARY" if framework else "EXECUTABLE")) or (ident!=root and kind!="STATIC_LIBRARY"):
            blockers.append(f"{tname}: unsupported target type {kind}")
        if not SAFE_NAME.fullmatch(tname): blockers.append(f"{tname}: incompatible RecompKit target name")
        deps=t.get("dependencies",[])
        if not isinstance(deps,list) or len(deps)>MAX_TARGETS: raise ValueError("invalid dependency list")
        dep_ids=[]
        for dep in deps:
            if not isinstance(dep,dict) or not isinstance(dep.get("id"),str): raise ValueError("invalid dependency")
            if dep["id"] not in dep_ids: dep_ids.append(dep["id"])
        sources=t.get("sources",[]); groups=t.get("compileGroups",[])
        if not isinstance(sources,list) or len(sources)>MAX_SOURCES or not isinstance(groups,list) or len(groups)>MAX_SOURCES:
            raise ValueError("invalid source inventory")
        # Keep exact compile-group ownership and report flags without running them.
        summaries=[]
        for idx,g in enumerate(groups):
            if not isinstance(g,dict): raise ValueError("invalid compile group record")
            language=g.get("language")
            if language is not None and (not isinstance(language,str) or len(language)>32): raise ValueError("invalid language")
            if language is not None and language not in {"C","CXX","OBJC","OBJCXX"}:
                blockers.append(f"{tname}: unsupported compile language {language}")
            flags=g.get("compileCommandFragments",[])
            includes=g.get("includes",[])
            defines=g.get("defines",[])
            if not all(isinstance(v,list) and len(v)<=4096 for v in (flags,includes,defines)):
                raise ValueError("invalid compile settings list")
            fragments=[]
            for row in flags:
                if not isinstance(row,dict) or not isinstance(row.get("fragment"),str) or len(row["fragment"])>8192:
                    raise ValueError("invalid compile fragment")
                fragments.append(row["fragment"])
            summaries.append({"index":idx,"language":language,"source_count":0,
                "compile_fragments":fragments,"include_count":len(includes),"define_count":len(defines)})
        compiled=[]; generated=[]
        for s in sources:
            if not isinstance(s,dict) or not isinstance(s.get("path"),str) or not s["path"] or any(ord(c)<32 for c in s["path"]):
                raise ValueError("invalid source path")
            if "compileGroupIndex" in s:
                idx=s["compileGroupIndex"]
                if type(idx) is not int or not 0<=idx<len(groups): raise ValueError("invalid compile group")
                if s["path"] in compiled: raise ValueError("duplicate compiled source")
                compiled.append(s["path"]); summaries[idx]["source_count"]+=1
            if s.get("isGenerated") is True: generated.append(s["path"])
        link=t.get("link",{})
        if not isinstance(link,dict): raise ValueError("invalid link record")
        link_rows=link.get("commandFragments",[])
        if not isinstance(link_rows,list) or len(link_rows)>4096: raise ValueError("invalid link fragments")
        link_fragments=[]
        for row in link_rows:
            if not isinstance(row,dict) or not isinstance(row.get("fragment"),str) or len(row["fragment"])>8192 or not isinstance(row.get("role"),str) or len(row["role"])>64:
                raise ValueError("invalid link fragment")
            link_fragments.append({"role":row["role"],"fragment":row["fragment"]})
        records[ident]={"id":ident,"name":tname,"type":kind,"target_json":ref["jsonFile"],
            "dependencies":dep_ids,"compiled_sources":compiled,"generated_inputs":generated,
            "compile_groups":summaries,"link_fragments":link_fragments}
        for dep in dep_ids: visit(dep)
        visiting.remove(ident); done.add(ident); ordered.append(ident)
    visit(root)
    if len(records)-1>32: blockers.append("more than 32 library targets")
    names=[r["name"].casefold() for r in records.values()]
    if len(names)!=len(set(names)): blockers.append("duplicate target names (case-insensitive)")
    owners={}
    for r in records.values():
        for source in r["compiled_sources"]:
            if source in owners: blockers.append(f"{source}: compiled in multiple targets; manual review required")
            owners[source]=r["name"]
        if not r["compiled_sources"]: blockers.append(f'{r["name"]}: no compiled sources')
    source_count=sum(len(r["compiled_sources"]) for r in records.values())
    if source_count>2048: blockers.append("more than 2048 total compiled sources")
    for ident,r in records.items():
        if ident!=root and len(r["compiled_sources"])>512:
            blockers.append(f'{r["name"]}: more than 512 archive members')
    # Explicit, still-reviewable CLI dependency suggestions for the converter.
    target_deps=[]
    for ident in reversed(ordered):
        if ident==root: continue
        r=records[ident]
        names=[records[d]["name"] for d in r["dependencies"] if d!=root]
        if names and SAFE_NAME.fullmatch(r["name"]) and all(SAFE_NAME.fullmatch(n) for n in names):
            target_deps.append(r["name"]+"="+",".join(names))
    # Reversed postorder places dependents before dependencies; not proof of actual link order.
    return {"schema":1,"status":"blocked" if blockers else "needs_compile_and_link_review",
        "configuration":config,"app":app,"requested_product":"framework" if framework else "app","total_compiled_sources":source_count,
        "candidate_target_deps":target_deps,"targets":[records[i] for i in reversed(ordered)],
        "archive_order_candidate":[records[i]["name"] for i in reversed(ordered) if i!=root],
        "blockers":blockers,"limitations":["Dependency edges may be build-order-only; inspect link fragments and actual link requirements.",
        "Paths and generated files are inventory only; run preflight-cmake-project.py against the same configuration.",
        "No manifest, compiler invocation or CMake configuration was performed."]}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("codemodel",type=pathlib.Path)
    p.add_argument("--config",required=True)
    p.add_argument("--app",required=True)
    p.add_argument("--framework-target",action="store_true",help="review a SHARED_LIBRARY root as a separate iOS framework; verify target properties manually")
    a=p.parse_args()
    try:
        result=plan(a.codemodel,a.config,a.app,a.framework_target)
        print(json.dumps(result,indent=2,ensure_ascii=True))
        return 2 if result["status"]=="blocked" else 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as e:
        print(f"Import plan refused: {e}",file=sys.stderr)
        return 2
if __name__=="__main__": raise SystemExit(main())
