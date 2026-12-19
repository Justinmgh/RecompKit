#!/usr/bin/env python3
"""Stage small original projects for on-device validation; no external assets."""
import json
import pathlib
import shutil
import sys
ROOT=pathlib.Path(__file__).resolve().parents[1]

def prepare(app, archive):
    app=pathlib.Path(app)
    manifest=json.loads((ROOT/'examples/manifest/recompkit.json').read_text())
    def make(folder,name,bundle):
        project=app/folder
        project.mkdir(parents=True,exist_ok=True)
        for src in (ROOT/'fixtures').iterdir():
            if src.is_file():shutil.copyfile(src,project/src.name)
        data=dict(manifest,name=name,bundle_id=bundle)
        return project,data
    project,data=make('project-library','RKLibraryExample','dev.recompkit.libexample')
    (project/'libs').mkdir(exist_ok=True)
    shutil.copyfile(archive,project/'libs/libfactor.a')
    (project/'helper.c').write_text('extern int rk_library_factor(void);\nint rk_factor(void) { return rk_library_factor(); }\n')
    data['static_libraries']=['libs/libfactor.a']
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    project,data=make('project-large','RKLargeExample','dev.recompkit.largeexample')
    (project/'parts').mkdir(exist_ok=True)
    (project/'parts/part.h').write_text('#pragma once\n#define RK_PART_VALUE 1\n')
    parts=[]
    for i in range(32):
        name=f'parts/part_{i:02}.c'
        (project/name).write_text(f'#include "part.h"\nint rk_part_{i:02}(void) {{ return RK_PART_VALUE; }}\n')
        parts.append(name)
    prototypes=''.join(f'extern int rk_part_{i:02}(void);\n' for i in range(32))
    sum_expr='+'.join(f'rk_part_{i:02}()' for i in range(32))
    (project/'helper.c').write_text(prototypes+f'int rk_factor(void) {{ return {sum_expr}; }}\n')
    data['sources']=list(data['sources'])+parts
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
if __name__=='__main__':
    prepare(sys.argv[1],sys.argv[2])
