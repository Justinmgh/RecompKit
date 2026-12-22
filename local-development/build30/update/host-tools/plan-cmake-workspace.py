#!/usr/bin/env python3
"""Read configured CMake File API; produce a reviewed workspace graph draft, never execute build commands."""
import argparse, importlib.util, json, pathlib, sys
s=importlib.util.spec_from_file_location('rk_plan',pathlib.Path(__file__).with_name('plan-cmake-import.py'))
planner=importlib.util.module_from_spec(s);s.loader.exec_module(planner)
def draft(model,config,app,links,runtime,edges):
    graph=planner.plan(model,config,app)
    rows=graph['targets']
    byid={r['id']:r for r in rows};byname={r['name']:r for r in rows}
    if len(byname)!=len(rows) or len({n.casefold() for n in byname})!=len(rows):raise ValueError("duplicate product names")
    if len(rows)<2 or len(rows)>17 or byname[app]['type']!='EXECUTABLE':raise ValueError("expected app and 1–16 dependencies")
    if any(not planner.SAFE_NAME.fullmatch(r['name']) or (r['name']!=app and r['type'] not in ('STATIC_LIBRARY','SHARED_LIBRARY')) for r in rows):raise ValueError("unsupported target name or type")
    if any(not r['compiled_sources'] for r in rows):raise ValueError("empty compiled target")
    non_type=[b for b in graph['blockers'] if not b.endswith('unsupported target type SHARED_LIBRARY')]
    if non_type:raise ValueError('; '.join(non_type))
    names=set(byname)-{app}
    if set(edges)!=names:raise ValueError("provide explicit reviewed --requires for every module, including empty leaves")
    roots=list(links)+list(runtime)
    if not roots or len(roots)!=len(set(roots)) or not set(roots)<=names:raise ValueError("invalid root links")
    if any(byname[n]['type']!='SHARED_LIBRARY' for n in runtime):raise ValueError("runtime-only target must be shared")
    for n,deps in edges.items():
        declared={byid[d]['name'] for d in byname[n]['dependencies']}
        if len(deps)!=len(set(deps)) or not set(deps)<=names or not set(deps)<=declared or n in deps:raise ValueError(f"{n}: invalid reviewed edges")
        if byname[n]['type']=='STATIC_LIBRARY' and deps:raise ValueError(f"{n}: static module must be a leaf")
    seen=set();active=set();order=[]
    def visit(n):
        if n in active:raise ValueError("dependency cycle")
        if n in seen:return
        active.add(n)
        for d in edges[n]:visit(d)
        active.remove(n);seen.add(n);order.append(n)
    for n in roots:visit(n)
    if seen!=names:raise ValueError("unreachable CMake target")
    return {'status':'draft_requires_manual_review','manifest_fields':{'workspace_targets':[{'name':n,'depends_on':edges[n]} for n in order],'workspace_links':list(links),'workspace_runtime':list(runtime)},'module_inventory':[{'name':n,'product_type':'framework' if byname[n]['type']=='SHARED_LIBRARY' else 'static_library','sources':byname[n]['compiled_sources'],'link_fragments':byname[n]['link_fragments']} for n in order],'limitations':['No CMake execution or project materialization. Explicit edges must reflect actual link requirements, not only build order. Verify framework identity, flags, generated inputs and external dependencies.']}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('codemodel',type=pathlib.Path);p.add_argument('--config',required=True);p.add_argument('--app',required=True);p.add_argument('--link',action='append',default=[]);p.add_argument('--runtime',action='append',default=[]);p.add_argument('--requires',action='append',default=[],metavar='NAME=DEP,DEP')
    a=p.parse_args()
    try:
        edges={}
        for spec in a.requires:
            name,sep,tail=spec.partition('=')
            if not sep or name in edges:raise ValueError("invalid or duplicate --requires")
            edges[name]=tail.split(',') if tail else []
        print(json.dumps(draft(a.codemodel,a.config,a.app,a.link,a.runtime,edges),indent=2))
    except (ValueError,OSError,TypeError,KeyError,AttributeError,RecursionError) as e:
        print(f"Workspace plan refused: {e}",file=sys.stderr);return 2
    return 0
if __name__=='__main__':raise SystemExit(main())
