#!/usr/bin/env python3
"""Stage small original projects for on-device validation; no external assets."""
import json
import pathlib
import shutil
import sys
ROOT=pathlib.Path(__file__).resolve().parents[1]

def prepare(app, archive, framework=None):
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
    # Separate schema-2 fixture; preserve the existing schema-1 archive/stress workloads.
    project,data=make('project-target-settings','RKTargetSettingsExample','dev.recompkit.targetsettings')
    data.update(schema=2,include_dirs=['shared'],defines=dict(data['defines'],RK_TARGET_VALUE='1'))
    shared=project/'shared';shared.mkdir(exist_ok=True)
    (shared/'common.h').write_text('#pragma once\n#define RK_COMMON 3\n')
    (shared/'priority.h').write_text('#pragma once\n#define RK_PRIORITY 1\n')
    targets=[]
    for name,value,private,opt in [('Left',2,5,'0'),('Right',4,7,'3')]:
        folder=name.lower()
        inc=project/folder/'include';inc.mkdir(parents=True,exist_ok=True)
        (inc/'target_value.h').write_text(f'#pragma once\n#define RK_PRIVATE {private}\n')
        # Shared include directories must precede target-specific ones.
        (inc/'priority.h').write_text('#error Target header must not shadow shared priority.h\n')
        sources=[]
        for i in range(2):
            symbol=f'rk_{folder}_{i}'
            relative=f'{folder}/part_{i}.c'
            source=project/relative
            source.write_text('#include "common.h"\n#include "priority.h"\n#include "target_value.h"\n'
                              '#ifndef RK_TARGET_SIDE\n#error Missing target define\n#endif\n'
                              f'#if RK_TARGET_SIDE != {value}\n#error Wrong target settings\n#endif\n'
                              f'int {symbol}(void) {{ return RK_TARGET_VALUE + RK_PRIVATE + RK_COMMON + RK_PRIORITY; }}\n')
            sources.append(relative)
        targets.append(dict(name=name,sources=sources,optimization=opt,include_dirs=[folder+'/include'],
                            defines={'RK_TARGET_VALUE':str(value),'RK_TARGET_SIDE':str(value)}))
    data['library_targets']=targets
    (project/'helper.c').write_text('#include "priority.h"\n'
        '#if RK_TARGET_VALUE != 1 || defined(RK_TARGET_SIDE) || RK_PRIORITY != 1\n'
        '#error Target-scoped settings leaked into app sources\n#endif\n'
        'extern int rk_left_0(void), rk_left_1(void), rk_right_0(void), rk_right_1(void);\n'
        'int rk_factor(void) { return rk_left_0()+rk_left_1()+rk_right_0()+rk_right_1(); }\n')
    (project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    # Real bundle data: both a nested directory and a root file must be readable at runtime.
    resource_project=app/'project-resources'
    shutil.copytree(project,resource_project,dirs_exist_ok=True)
    data=dict(data,name='RKResourceExample',bundle_id='dev.recompkit.resourceexample',resources=['Assets','config.txt'])
    (resource_project/'Assets/sub').mkdir(parents=True,exist_ok=True)
    (resource_project/'Assets/sub/message.txt').write_text('resource-ok')
    (resource_project/'config.txt').write_text('config-ok')
    main=resource_project/'main.m'
    main.write_text(main.read_text().replace('label.text = rk_message();',
        'NSString *one=[NSString stringWithContentsOfFile:[NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:@"Assets/sub/message.txt"] encoding:NSUTF8StringEncoding error:NULL];\n'
        '    NSString *two=[NSString stringWithContentsOfFile:[NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:@"config.txt"] encoding:NSUTF8StringEncoding error:NULL];\n'
        '    label.numberOfLines=0; label.text=[NSString stringWithFormat:@"%@\\n%@",rk_message(),([one isEqualToString:@"resource-ok"] && [two isEqualToString:@"config-ok"])?@"Resources OK":@"Resources FAILED"];'))
    (resource_project/'recompkit.json').write_text(json.dumps(data,indent=2)+'\n')
    if framework is not None:
        # Combined device fixture: schema 2 + two archive targets + resources + an embedded
        # framework. Incremental check: edit shared/common.h -> only Left/Right/app objects that
        # include it miss; then edit Assets/sub/message.txt -> zero compiles, repackage only.
        full=app/'project-framework'
        shutil.copytree(resource_project,full,dirs_exist_ok=True)
        shutil.copytree(framework,full/'Vendor'/'RKFx.framework',dirs_exist_ok=True,symlinks=False)
        helper=(full/'helper.c').read_text()
        marker='int rk_factor(void) { return rk_left_0()+rk_left_1()+rk_right_0()+rk_right_1(); }'
        assert marker in helper
        (full/'helper.c').write_text(helper.replace(marker,'extern int rk_fx_value(void);\nint rk_factor(void) { return rk_left_0()+rk_left_1()+rk_right_0()+rk_right_1()+rk_fx_value(); }'))
        fdata=dict(data,name='RKFrameworkExample',bundle_id='dev.recompkit.frameworkexample',embedded_frameworks=['Vendor/RKFx.framework'])
        (full/'recompkit.json').write_text(json.dumps(fdata,indent=2)+'\n')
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
    prepare(sys.argv[1],sys.argv[2],sys.argv[3] if len(sys.argv)>3 else None)
