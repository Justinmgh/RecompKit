#!/usr/bin/env python3
"""Read an existing CMake File API configuration and compile database.
Produce an exact-source manifest candidate plus mandatory linker review; no build/configure.
"""
import argparse,json,pathlib,sys
from importlib.util import spec_from_file_location,module_from_spec
HERE=pathlib.Path(__file__).resolve().parent
def load(filename):
    s=spec_from_file_location(filename.replace("-","_"),HERE/filename)
    m=module_from_spec(s);s.loader.exec_module(m);return m
planner=load("plan-cmake-import.py")
pre=load("preflight-cmake-project.py")
compiler=pre.compiler
def candidate(root,model,config,app,entries,*,name,bundle_id,source_root=None,frameworks=("UIKit","Foundation"),libraries=(),resources=(),system_libraries=(),weak_frameworks=(),framework_product=False):
    root=pathlib.Path(root).resolve(strict=True)
    source_root=pathlib.Path(source_root or root).resolve(strict=True)
    if source_root!=root and root not in source_root.parents:raise ValueError("source root outside project")
    if not isinstance(entries,list) or len(entries)>8192:raise ValueError("invalid compile database")
    model=pathlib.Path(model)
    graph=planner.plan(model,config,app,framework_product)
    if graph["status"]=="blocked":raise ValueError("; ".join(graph["blockers"]))
    ownership={};wanted=set();inventories={};links=None;app_sources=None
    budget=[planner.MAX_TOTAL_JSON]
    for target in graph["targets"]:
        raw=planner.read_json(model.parent/target["target_json"],budget)
        if any(raw.get(k)!=target[k] for k in ("name","id","type")):raise ValueError("File API target changed during planning")
        inv=pre.source_inventory(raw,root,source_root)
        if inv["errors"]:raise ValueError("missing/unsupported inputs: "+str(inv["errors"]))
        sources=inv["compiled_sources"]
        if wanted.intersection(sources):raise ValueError("duplicate normalized target ownership")
        wanted.update(sources);inventories[target["name"]]=inv
        if target["name"]==app:
            links=pre.linker.audit(raw,framework_product);app_sources=sources
        else:ownership[target["name"]]=sources
    matched={}
    ignored=0
    for entry in entries:
        if not isinstance(entry,dict) or not isinstance(entry.get("directory"),str) or not isinstance(entry.get("file"),str):
            raise ValueError("malformed compile database entry")
        directory=pathlib.Path(entry["directory"])
        if not directory.is_absolute():raise ValueError("compile directory must be absolute")
        try:rel=compiler.relative(root,directory,entry["file"])
        except (ValueError,OSError) as exc:
            # Even unrelated entries must have unambiguous paths. Do not silently hide aliasing.
            raise ValueError("compile database path needs review: "+str(exc)) from exc
        if rel not in wanted:ignored+=1;continue
        if rel in matched:raise ValueError("multiple compile commands for selected source: "+rel)
        matched[rel]=entry
    if set(matched)!=wanted:raise ValueError("missing compile commands: "+", ".join(sorted(wanted-set(matched))))
    ordered=[matched[p] for p in app_sources]+[matched[p] for paths in ownership.values() for p in paths]
    manifest=compiler.convert(root,ordered,name,bundle_id,list(frameworks),list(libraries),
        product_type="framework" if framework_product else "app",per_target_settings=bool(ownership),library_source_map=ownership,resources=resources,
        target_deps=graph["candidate_target_deps"],system_libraries=system_libraries,weak_frameworks=weak_frameworks)
    # No auto-link inference. Explicit link choices are still the operator's responsibility.
    return {"schema":1,"status":"candidate_requires_link_and_device_review","manifest":manifest,
        "ignored_unselected_commands":ignored,"selected_source_count":len(wanted),"target_inventories":inventories,
        "link_review":links,"limitations":["Configuration consistency must be provided by the caller.",
        "Dependency edges may be build-order-only; archive order and link settings require review.",
        "CMake configure/generation, build steps, SDK, linkage, signing and device behavior were not executed."]}
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("project_root",type=pathlib.Path);p.add_argument("codemodel",type=pathlib.Path);p.add_argument("compile_database",type=pathlib.Path)
    p.add_argument("--config",required=True);p.add_argument("--app",required=True);p.add_argument("--name",required=True);p.add_argument("--bundle-id",required=True)
    p.add_argument("--source-root",type=pathlib.Path);p.add_argument("--framework",action="append");p.add_argument("--static-library",action="append",default=[])
    p.add_argument("--resource",action="append",default=[]);p.add_argument("--system-library",action="append",default=[])
    p.add_argument("--weak-framework",action="append",default=[]);p.add_argument("--write-candidate",type=pathlib.Path)
    p.add_argument("--framework-product",action="store_true",help="explicit SHARED_LIBRARY root; verify framework properties, install name and link settings")
    a=p.parse_args()
    try:
        entries=pre.read_json(a.compile_database,compiler.MAX_DATABASE_BYTES)
        result=candidate(a.project_root,a.codemodel,a.config,a.app,entries,name=a.name,bundle_id=a.bundle_id,source_root=a.source_root,
            frameworks=a.framework if a.framework is not None else ("UIKit","Foundation"),libraries=a.static_library,resources=a.resource,
            system_libraries=a.system_library,weak_frameworks=a.weak_framework,framework_product=a.framework_product)
        if a.write_candidate:
            # Exclusive create, never overwrite a project's existing manifest.
            with a.write_candidate.open("x",encoding="utf-8") as f:f.write(compiler.serialize_manifest(result["manifest"]))
        print(json.dumps(result,indent=2,ensure_ascii=True));return 0
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        print("CMake candidate refused: "+str(exc),file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
