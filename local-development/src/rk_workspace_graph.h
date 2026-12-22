#ifndef RK_WORKSPACE_GRAPH_H
#define RK_WORKSPACE_GRAPH_H
#include "rk_graph.h"

static NSURL *RKRunProject(NSURL *project, NSURL *sdk, NSString *sdkVersion, NSURL *root,
                          NSMutableDictionary *report, NSURL *reportURL, NSString **result) {
    NSString *why=nil;
    NSDictionary *manifest=RKLoadProjectManifest(project,&why);
    if(!manifest){*result=why?:@"Invalid manifest.";return nil;}
    NSArray *targets=manifest[@"workspace_targets"];
    if(!targets.count)return RKRunProjectProduct(project,sdk,sdkVersion,root,report,reportURL,result,nil,nil,nil,nil,NO);
    if(report[@"benchmark_id"]||report[@"checkpoint_limit"]){*result=@"Workspace builds require normal Build project.";return nil;}
    report[@"manifest"]=manifest;report[@"mode"]=@"project";report[@"workspace_status"]=@"planning";
    NSMutableArray *names=[NSMutableArray array],*manifests=[NSMutableArray array],*folders=[NSMutableArray array];
    NSMutableSet *bundleIDs=[NSMutableSet setWithObject:[manifest[@"bundle_id"] lowercaseString]];
    for(NSDictionary *target in targets){
        NSString *name=target[@"name"];
        NSURL *folder=RKProjectChild(project,[@"modules/" stringByAppendingString:name],YES);
        NSDictionary *child=folder?RKLoadProjectManifest(folder,&why):nil;
        BOOL framework=[child[@"product_type"] isEqual:@"framework"],archive=[child[@"product_type"] isEqual:@"static_library"];
        if(!child||![child[@"name"] isEqual:name]||(!framework&&!archive)||child[@"workspace_targets"]||
           (archive&&[target[@"depends_on"] count])||[bundleIDs containsObject:[child[@"bundle_id"] lowercaseString]]){
            *result=[NSString stringWithFormat:@"Invalid workspace module %@: %@. Static modules must be leaves; nested workspaces are not supported.",name,why?:@"product, name, dependency or bundle identity"];return nil;
        }
        [bundleIDs addObject:[child[@"bundle_id"] lowercaseString]];
        [names addObject:name];[manifests addObject:child];[folders addObject:folder];
    }
    for(NSString *name in manifest[@"workspace_runtime"])
        if(![manifests[[names indexOfObject:name]][@"product_type"] isEqual:@"framework"]){*result=@"Runtime-only workspace modules must be frameworks.";return nil;}
    uint32_t deps[16]={0},roots=0;unsigned order[16]={0};
    for(NSUInteger i=0;i<names.count;i++)for(NSString *dep in targets[i][@"depends_on"])deps[i]|=1u<<[names indexOfObject:dep];
    for(NSString *name in [manifest[@"workspace_links"] arrayByAddingObjectsFromArray:manifest[@"workspace_runtime"]?:@[]])roots|=1u<<[names indexOfObject:name];
    if(RKGraphOrder((unsigned)names.count,deps,roots,order)){*result=@"Invalid workspace graph.";return nil;}
    NSMutableArray *buildOrder=[NSMutableArray array];for(NSUInteger i=0;i<names.count;i++)[buildOrder addObject:names[order[i]]];
    report[@"workspace_order"]=buildOrder;
    NSFileManager *fm=NSFileManager.defaultManager;
    // Private output directory outside rk-build-* namespace, retained only for this run.
    NSURL *artifacts=[root URLByAppendingPathComponent:@"workspace-artifacts" isDirectory:YES];
    NSURL *fwRoot=[artifacts URLByAppendingPathComponent:@"Frameworks" isDirectory:YES];
    if(![fm createDirectoryAtURL:fwRoot withIntermediateDirectories:YES attributes:nil error:NULL]){
        *result=@"Cannot create workspace outputs.";return nil;
    }
    NSMutableArray *embedded=[NSMutableArray array],*runtime=[NSMutableArray array],*rows=[NSMutableArray array];
    NSMutableDictionary *archives=[NSMutableDictionary dictionary];
    report[@"workspace_modules"]=rows;
    @try {
        // Prebuilt app frameworks are already validated; stage an isolated copy.
        NSMutableSet *frameworkNames=[NSMutableSet set];
        for(NSUInteger i=0;i<names.count;i++)if([manifests[i][@"product_type"] isEqual:@"framework"])
            [frameworkNames addObject:[[names[i] stringByAppendingPathExtension:@"framework"] lowercaseString]];
        for(NSString *relative in manifest[@"embedded_frameworks"]){
            NSString *leaf=relative.lastPathComponent;
            if([frameworkNames containsObject:leaf.lowercaseString]||names.count+[(NSArray *)manifest[@"embedded_frameworks"] count]>16){*result=@"Workspace framework collision or limit exceeded.";return nil;}
            [frameworkNames addObject:leaf.lowercaseString];
            NSURL *source=RKProjectChild(project,relative,YES);
            NSURL *dest=[fwRoot URLByAppendingPathComponent:leaf];
            if(!source||![fm copyItemAtURL:source toURL:dest error:NULL]){*result=@"Cannot stage prebuilt framework.";return nil;}
            [embedded addObject:leaf];
            if([manifest[@"runtime_frameworks"] containsObject:relative])[runtime addObject:leaf];
        }
        report[@"workspace_status"]=@"building";
        for(NSString *name in buildOrder){
            NSUInteger i=[names indexOfObject:name];NSDictionary *child=manifests[i];
            BOOL dynamic=[child[@"product_type"] isEqual:@"framework"];
            NSArray *direct=targets[i][@"depends_on"];
            NSMutableArray *childArchives=[NSMutableArray array],*childRuntime=[NSMutableArray array];
            for(NSString *dep in direct)if(archives[dep])[childArchives addObject:archives[dep]];
            // Already built framework closure is available for dependency validation,
            // but only explicitly declared direct dependencies enter the linker.
            for(NSString *leaf in embedded)if(![direct containsObject:[leaf stringByDeletingPathExtension]])[childRuntime addObject:leaf];
            NSURL *moduleRun=[artifacts URLByAppendingPathComponent:[@"run-" stringByAppendingString:name] isDirectory:YES];
            if(![fm createDirectoryAtURL:moduleRun withIntermediateDirectories:NO attributes:nil error:NULL]){*result=@"Cannot create module run folder.";return nil;}
            NSURL *moduleReportURL=[moduleRun URLByAppendingPathComponent:@"report.json"];
            NSMutableDictionary *module=[@{@"schema":@1,@"steps":[NSMutableArray array],@"detailed_stage_metrics":report[@"detailed_stage_metrics"]?:@NO,@"status":@"running"} mutableCopy];
            __block NSString *failure=nil;__block NSURL *output=nil;
            int rc=stage([@"Build workspace module: " stringByAppendingString:name],report,reportURL,^int{
                NSString *localFailure=nil;
                output=RKRunProjectProduct(folders[i],sdk,sdkVersion,moduleRun,module,moduleReportURL,&localFailure,
                    dynamic?fwRoot:nil,dynamic?[embedded copy]:nil,dynamic?childRuntime:nil,childArchives,dynamic);
                failure=localFailure;
                module[@"status"]=output?@"passed_project_build":@"failed";
                module[@"summary"]=failure?:@"Module failed.";
                if(!saveReport(module,moduleReportURL))return 126;
                [rows addObject:@{@"name":name,@"status":module[@"status"],@"product":child[@"product_type"],
                   @"summary":module[@"summary"],@"translation_units":module[@"translation_units"]?:@0,
                   @"cache_hits":module[@"cache_hits"]?:@0,@"cache_misses":module[@"cache_misses"]?:@0,
                   @"direct_dependencies":direct,@"framework":module[@"framework"]?:@{},
                   @"artifact_sha256":module[@"framework_sha256"]?:module[@"archive_sha256"]?:@""}];
                return output?0:10;
            });
            if(rc){if(module[@"stop_reason"])report[@"stop_reason"]=module[@"stop_reason"];*result=[NSString stringWithFormat:@"Workspace module %@ failed: %@",name,failure?:@"See build log."];return nil;}
            if(dynamic)[embedded addObject:[name stringByAppendingPathExtension:@"framework"]];
            else archives[name]=output.path;
        }
        NSMutableArray *appArchives=[NSMutableArray array];
        for(NSString *name in manifest[@"workspace_links"])if(archives[name])[appArchives addObject:archives[name]];
        for(NSString *name in names){
            if([manifests[[names indexOfObject:name]][@"product_type"] isEqual:@"framework"]&&![manifest[@"workspace_links"] containsObject:name])
                [runtime addObject:[name stringByAppendingPathExtension:@"framework"]];
        }
        report[@"workspace_status"]=@"linking_app";
        NSURL *output=RKRunProjectProduct(project,sdk,sdkVersion,root,report,reportURL,result,fwRoot,embedded,runtime,appArchives,NO);
        report[@"workspace_status"]=output?@"passed":@"failed";
        if(output)*result=[NSString stringWithFormat:@"Workspace built: %@ • %lu modules. Export IPA, sign all embedded frameworks and install.",manifest[@"name"],(unsigned long)rows.count];
        return output;
    } @finally {
        if(![report[@"workspace_status"] isEqual:@"passed"])report[@"workspace_status"]=@"failed";
        [fm removeItemAtURL:artifacts error:NULL];
    }
}
#endif
