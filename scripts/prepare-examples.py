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
    def parts_example(folder,name,bundle,total,archive_targets=False,groups=2):
        project,data=make(folder,name,bundle)
        (project/'parts').mkdir(exist_ok=True)
        (project/'parts/part.h').write_text('#pragma once\n#define RK_PART_VALUE 1\n')
        parts=[]
        width=3 if archive_targets else 2
        for i in range(total):
            path=f'parts/part_{i:0{width}}.c'
            (project/path).write_text(f'#include "part.h"\nint rk_part_{i:0{width}}(void) {{ return RK_PART_VALUE; }}\n')
            parts.append(path)
        prototypes=''.join(f'extern int rk_part_{i:0{width}}(void);\n' for i in range(total))
        sum_expr='+'.join(f'rk_part_{i:0{width}}()' for i in range(total))
        (project/'helper.c').write_text(prototypes+f'int rk_factor(void) {{ return {sum_expr}; }}\n')
        if archive_targets:
            data['library_targets']=[dict(name='FirstHalf',sources=parts[:total//2]),dict(name='SecondHalf',sources=parts[total//2:])] if groups==2 else [dict(name=f'Group{i+1}',sources=parts[i*total//groups:(i+1)*total//groups]) for i in range(groups)]
        else:
            data['sources']=list(data['sources'])+parts
        (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    parts_example('project-large','RKLargeExample','dev.recompkit.largeexample',32)
    parts_example('project-scale','RKScaleExample','dev.recompkit.scaleexample',256,True)
    parts_example('project-stress','RKStressExample','dev.recompkit.stressexample',1020,True,4)
    left='extern int rk_library_base(void);\nint rk_library_factor(void) { return rk_library_base()+2; }\n'
    right='int rk_library_base(void) { return 7; }\n'
    project,data=make('project-archive','RKArchiveExample','dev.recompkit.archiveexample')
    (project/'libs').mkdir(exist_ok=True)
    (project/'libs/left.c').write_text(left)
    (project/'libs/right.c').write_text(right)
    (project/'helper.c').write_text('extern int rk_library_factor(void);\nint rk_factor(void) { return rk_library_factor(); }\n')
    data['library_targets']=[dict(name='Left',sources=['libs/left.c']),dict(name='Right',sources=['libs/right.c'])]
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    project=app/'project-source-library';project.mkdir(exist_ok=True)
    (project/'left.c').write_text(left);(project/'right.c').write_text(right)
    data=dict(manifest,name='RKSourceLibrary',bundle_id='dev.recompkit.sourcelibrary',product_type='static_library',
              sources=['left.c','right.c'],frameworks=[],defines={})
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    project,data=make('project-resume','RKResumeExample','dev.recompkit.resumeexample')
    parts=[]
    for i in range(8):
        filename=f'extra_{i}.c';parts.append(filename)
        (project/filename).write_text(f'int rk_extra_{i}(void) {{ return {i}; }}\n')
    (project/'finish.c').write_text('#error Intentional recovery test: remove this line before retrying.\nint rk_finished(void) { return 1; }\n')
    data['sources']=list(data['sources'])+parts+['finish.c']
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
if __name__=='__main__':
    prepare(sys.argv[1],sys.argv[2])
