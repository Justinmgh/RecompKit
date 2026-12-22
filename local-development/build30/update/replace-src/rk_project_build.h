#pragma once
#include <string.h>
#include "rk_depfile.h"
#include "rk_selfhost_identity.h"
#include "rk_read_batch.h"
#include "rk_preprocess_audit.h"
#include "rk_closed_preprocess.h"
#include "rk_generated.h"
// Included after main.m's serial invoke(), stage() and saveReport() helpers.
static int RKWriteArchive(NSArray<NSString *> *objects,NSURL *output,NSDictionary **info){
    if(!objects.count||objects.count>512)return 9;
    const char **paths=calloc(objects.count,sizeof(*paths));
    if(!paths)return 9;
    for(NSUInteger i=0;i<objects.count;i++)paths[i]=objects[i].fileSystemRepresentation;
    int rc=rk_archive_write(output.fileSystemRepresentation,paths,objects.count);
    free(paths);
    if(rc){fprintf(stderr,"Cannot create indexed device archive.\n");return 9;}
    unsigned count=0;NSString *hash=RKFileSHA256(output);NSNumber *bytes=nil;
    if(!hash||rk_archive_check(output.fileSystemRepresentation,&count)||count!=objects.count||
       ![output getResourceValue:&bytes forKey:NSURLFileSizeKey error:NULL]||!bytes)return 9;
    if(info)*info=@{@"sha256":hash,@"objects":@(count),@"bytes":bytes};
    return 0;
}


// Only immutable path arrays and per-index retained result slots are
// shared with worker threads. No compiler, UI, cache or report mutation.
typedef struct {
    __unsafe_unretained NSArray<NSURL *> *files;
    void **slots;
    BOOL validateArchives;
} RKReadFileContext;
static int RKReadFileTask(size_t index,void *opaque){
    RKReadFileContext *ctx=(RKReadFileContext *)opaque;
    @autoreleasepool {
        @try {
            NSURL *file=ctx->files[index];
            unsigned count=0;
            if(ctx->validateArchives&&rk_archive_check(file.fileSystemRepresentation,&count))return 9;
            NSString *sha=RKFileSHA256(file);
            if(!sha)return 9;
            NSDictionary *row=ctx->validateArchives?@{@"sha256":sha,@"objects":@(count)}:@{@"sha256":sha};
            ctx->slots[index]=(void *)CFBridgingRetain(row);
            return 0;
        }@catch(NSException *ex){(void)ex;return 9;}
    }
}
static NSArray<NSDictionary *> *RKReadFiles(NSArray<NSURL *> *files,BOOL validateArchives,
                                             NSMutableDictionary *report,NSUInteger *failedIndex){
    if(failedIndex)*failedIndex=NSNotFound;
    if(!files.count)return @[];
    unsigned workers=1,actual=0;
#if TARGET_OS_IOS
    NSProcessInfo *pi=NSProcessInfo.processInfo;
    workers=RKReadWorkerLimit(os_proc_available_memory(),pi.physicalMemory,(unsigned)pi.activeProcessorCount,
        pi.lowPowerModeEnabled||pi.thermalState>=NSProcessInfoThermalStateFair,
        [report[@"execution_policy"][@"independent_read_workers_cap"] unsignedIntValue],(unsigned)files.count);
#endif
    void **slots=calloc(files.count,sizeof(*slots));
    if(!slots)return nil;
    RKReadFileContext context={files,slots,validateArchives};
    size_t failed=SIZE_MAX;
    NSTimeInterval start=NSProcessInfo.processInfo.systemUptime;
    int rc=RKRunReadBatch(files.count,workers,RKReadFileTask,&context,&actual,&failed);
    double seconds=NSProcessInfo.processInfo.systemUptime-start;
    NSString *phase=validateArchives?@"static_library_read_seconds":@"archive_member_hash_seconds";
    report[phase]=@([report[phase] doubleValue]+seconds);
    report[@"read_batch_count"]=@([report[@"read_batch_count"] unsignedIntegerValue]+1);
    report[@"read_batch_jobs"]=@([report[@"read_batch_jobs"] unsignedIntegerValue]+(actual?files.count:0));
    if(actual>1)report[@"read_batch_parallel_jobs"]=@([report[@"read_batch_parallel_jobs"] unsignedIntegerValue]+files.count);
    if(actual>[report[@"read_batch_max_workers"] unsignedIntValue])report[@"read_batch_max_workers"]=@(actual);
    NSMutableArray *ordered=[NSMutableArray arrayWithCapacity:files.count];
    for(NSUInteger i=0;i<files.count;i++){
        if(slots[i]){
            NSDictionary *row=CFBridgingRelease(slots[i]);
            [ordered addObject:row];
        }else rc=rc?:9;
    }
    free(slots);
    if(failedIndex&&failed!=SIZE_MAX)*failedIndex=(NSUInteger)failed;
    if(rc||ordered.count!=files.count)return nil;
    return ordered;
}

// Archive bytes are keyed by actual ordered member contents, not source names
// or mtimes. The writer emits deterministic ordinal member names.
static int RKCachedArchive(NSArray<NSString *> *members,NSURL *output,NSString *compilerHash,
        RKObjectCacheSession *session,NSMutableDictionary *report,NSDictionary **info){
    if(members.count<32||!session){
        report[@"archive_cache_bypasses"]=@([report[@"archive_cache_bypasses"] unsignedIntegerValue]+1);
        return RKWriteArchive(members,output,info);
    }
    NSMutableArray *fields=[@[@"RecompKit-archive-v1",compilerHash] mutableCopy];
    NSMutableArray *urls=[NSMutableArray arrayWithCapacity:members.count];
    for(NSString *path in members)[urls addObject:[NSURL fileURLWithPath:path]];
    NSArray *rows=RKReadFiles([urls copy],NO,report,NULL);
    if(!rows)[fields removeAllObjects];
    else for(NSDictionary *row in rows)[fields addObject:row[@"sha256"]];
    NSString *key=fields.count?RKCacheKey(fields):nil;
    if(!key){
        report[@"archive_cache_bypasses"]=@([report[@"archive_cache_bypasses"] unsignedIntegerValue]+1);
        return RKWriteArchive(members,output,info);
    }
    NSFileManager *fm=NSFileManager.defaultManager;
    if([session restoreKey:key to:output]){
        unsigned count=0;NSString *hash=RKFileSHA256(output);NSNumber *bytes=nil;
        if(hash&&!rk_archive_check(output.fileSystemRepresentation,&count)&&count==members.count&&
           [output getResourceValue:&bytes forKey:NSURLFileSizeKey error:NULL]&&bytes){
            report[@"archive_cache_hits"]=@([report[@"archive_cache_hits"] unsignedIntegerValue]+1);
            if(info)*info=@{@"sha256":hash,@"objects":@(count),@"bytes":bytes,@"cache":@"hit"};
            return 0;
        }
        if(![fm removeItemAtURL:output error:NULL])return 9;
    }
    report[@"archive_cache_misses"]=@([report[@"archive_cache_misses"] unsignedIntegerValue]+1);
    NSDictionary *built=nil;
    int status=RKWriteArchive(members,output,&built);
    if(status)return status;
    BOOL stored=[session storeKey:key object:output];
    NSString *counter=stored?@"archive_cache_writes":@"archive_cache_store_failures";
    report[counter]=@([report[counter] unsignedIntegerValue]+1);
    if(info){NSMutableDictionary *entry=[built mutableCopy];entry[@"cache"]=@"miss";*info=entry;}
    return 0;
}
static int RKCollectDependency(const char *bytes,size_t size,void *context){
    NSMutableArray *paths=(__bridge NSMutableArray *)context;
    NSString *path=[[NSString alloc] initWithBytes:bytes length:size encoding:NSUTF8StringEncoding];
    if(!path)return -1;
    [paths addObject:path];
    return 0;
}
// A missing, unsupported or malformed depfile must not affect compilation.
// Paths are reported for analysis only, not trusted as a complete cache key.
static NSDictionary *RKDependencyInventory(NSURL *dep,NSURL *project,NSURL *sdk,NSString *resourceDir,NSUInteger *pathBudget,NSArray **auditPaths){
    NSURL *file=RKProjectChild(dep.URLByDeletingLastPathComponent,dep.lastPathComponent,NO);
    NSNumber *size=nil;
    if(!file||![file getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||
       !size.unsignedLongLongValue||size.unsignedLongLongValue>1024*1024)return nil;
    NSData *data=[NSData dataWithContentsOfURL:file];
    if(!data||data.length>1024*1024)return nil;
    NSMutableArray *paths=[NSMutableArray array];
    int count=RKParseDepfile(data.bytes,data.length,RKCollectDependency,(__bridge void *)paths);
    if(count<0)return nil;
    if(auditPaths)*auditPaths=[paths copy];
    NSString *projectPrefix=[project.path stringByAppendingString:@"/"];
    NSString *sdkPrefix=[sdk.path stringByAppendingString:@"/"];
    NSString *resourcePrefix=[resourceDir stringByAppendingString:@"/"];
    NSMutableOrderedSet *relative=[NSMutableOrderedSet orderedSet];
    NSUInteger projectCount=0,sdkCount=0,resourceCount=0,otherCount=0;
    for(NSString *path in paths){
        if([path hasPrefix:projectPrefix]){
            projectCount++;
            NSString *rel=[path substringFromIndex:projectPrefix.length];
            if(relative.count<256&&*pathBudget&&rel.length<=256&&![relative containsObject:rel]){
                [relative addObject:rel];(*pathBudget)--;
            }
        }else if([path hasPrefix:sdkPrefix])sdkCount++;
        else if([path hasPrefix:resourcePrefix])resourceCount++;
        else otherCount++;
    }
    return @{@"total":@(count),@"project":@(projectCount),@"sdk":@(sdkCount),
             @"toolchain":@(resourceCount),@"other":@(otherCount),
             @"project_paths":relative.array,@"project_paths_truncated":@(relative.count<projectCount)};
}


// Reference is the ordinary driver path, including real dependency capture.
static BOOL RKClosedReference(NSArray *preArgs,NSURL *work,NSURL *pre,NSURL *project,NSURL *sdk,
                              NSString *resourceDir,NSDictionary *signature){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *fresh=[work URLByAppendingPathComponent:@"closed-reference.pp"];
    NSURL *dep=[work URLByAppendingPathComponent:@"closed-reference.d"];
    [fm removeItemAtURL:fresh error:NULL];[fm removeItemAtURL:dep error:NULL];
    @try {
        NSMutableArray *check=[preArgs mutableCopy];check[check.count-1]=fresh.path;
        [check addObjectsFromArray:@[@"-MD",@"-MF",dep.path,@"-MT",@"rk-input"]];
        int checked=invoke(check,NO);
        if(checked)return NO;
        NSUInteger budget=0;NSArray *trace=nil;
        RKDependencyInventory(dep,project,sdk,resourceDir,&budget,&trace);
        NSString *freshHash=RKFileSHA256(fresh);
        return freshHash&&[freshHash isEqual:RKFileSHA256(pre)]&&RKClosedTraceMatches(signature,trace);
    }@finally{[fm removeItemAtURL:fresh error:NULL];[fm removeItemAtURL:dep error:NULL];}
}

static NSURL *RKRunProjectProduct(NSURL *project, NSURL *sdk, NSString *sdkVersion, NSURL *root,
                          NSMutableDictionary *report, NSURL *reportURL, NSString **result,
                          NSURL *graphFrameworkRoot, NSArray *graphEmbedded, NSArray *graphRuntime,
                          NSArray *graphArchives, BOOL publishFramework) {
    NSFileManager *fm=NSFileManager.defaultManager;
    NSString *diagnostic=nil;
    NSDictionary *manifest=RKLoadProjectManifest(project,&diagnostic);
    if(!manifest){*result=diagnostic?:@"Invalid manifest.";return nil;}
    report[@"manifest"]=manifest;report[@"mode"]=@"project";
    NSArray *sources=manifest[@"sources"],*targets=manifest[@"library_targets"];
    BOOL archive=[manifest[@"product_type"] isEqual:@"static_library"];
    BOOL dynamic=[manifest[@"product_type"] isEqual:@"framework"];
    NSMutableArray *compileSources=[sources mutableCopy];
    for(NSDictionary *target in targets)[compileSources addObjectsFromArray:target[@"sources"]];
    report[@"product_type"]=manifest[@"product_type"];
    report[@"translation_units"]=@(compileSources.count);
    report[@"completed_translation_units"]=@0;
    report[@"read_batch_count"]=@0;report[@"read_batch_jobs"]=@0;
    report[@"read_batch_parallel_jobs"]=@0;report[@"read_batch_max_workers"]=@0;
    report[@"static_library_read_seconds"]=@0;report[@"archive_member_hash_seconds"]=@0;
    BOOL closedEnabled=[NSUserDefaults.standardUserDefaults boolForKey:@"RKClosedPreprocess"]&&
                       ![NSUserDefaults.standardUserDefaults boolForKey:@"RKPreprocessAudit"];
    if(report[@"benchmark_closed_override"])closedEnabled=[report[@"benchmark_closed_override"] boolValue];
    NSMutableDictionary *closedStats=[@{@"enabled":@(closedEnabled),@"eligible":@0,@"hits":@0,@"misses":@0,@"bypassed":@0,
        @"writes":@0,@"store_failures":@0,@"trace_rejected":@0,@"driver_fallbacks":@0,@"input_changes":@0,
        @"signature_seconds":@0,@"signature_bytes":@0,@"sample_checks":@0,@"sample_mismatches":@0,@"cold_reference_checks":@0,@"reference_mismatches":@0} mutableCopy];
    NSMutableDictionary *scanMemo=[NSMutableDictionary dictionary];
    for(NSString *field in @[@"scan_reuses",@"hash_bytes_saved",@"memo_bytes",@"fresh_scans",@"sample_restore_seconds",@"sample_reference_seconds"])
        closedStats[field]=@0;
    report[@"closed_preprocess"]=closedStats;report[@"dependency_units_reused"]=@0;
    report[@"restart_policy"]=@"Re-run project; verified cached objects/archives and opt-in closed preprocessing may be reused. Link always runs.";
    for(NSString *k in @[@"archive_cache_hits",@"archive_cache_misses",@"archive_cache_writes",@"archive_cache_store_failures",@"archive_cache_bypasses",@"dependency_units_captured",@"dependency_units_unavailable",@"dependency_driver_fallbacks"])report[k]=@0;
    NSMutableDictionary *dependencyInventory=[NSMutableDictionary dictionary];
    report[@"dependency_inventory"]=dependencyInventory;
    NSUInteger pathBudget=2048;
    __block BOOL dependencyDriverAvailable=YES,closedDriverAvailable=YES;

    report[@"cache_hits"]=@0;report[@"cache_misses"]=@0;report[@"cache_writes"]=@0;report[@"cache_store_failures"]=@0;
    // Only the serial builder owns this private temporary namespace.
    for(NSURL *old in [fm contentsOfDirectoryAtURL:fm.temporaryDirectory includingPropertiesForKeys:nil options:0 error:NULL]){
        NSString *oldName=old.lastPathComponent;
        if([oldName hasPrefix:@"rk-build-"]&&[[NSUUID alloc] initWithUUIDString:[oldName substringFromIndex:9]])
            [fm removeItemAtURL:old error:NULL];
    }
    NSURL *work=[fm.temporaryDirectory URLByAppendingPathComponent:[@"rk-build-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    NSURL *cache=RKObjectCacheURL();
    NSString *resources=NSBundle.mainBundle.resourcePath;
    NSString *clang=[resources stringByAppendingPathComponent:@"toolchain/bin/clang"];
    NSString *resourceDir=[resources stringByAppendingPathComponent:@"toolchain/lib/clang/22"];
    if(!saveReport(report,reportURL)||![fm createDirectoryAtURL:work withIntermediateDirectories:YES attributes:nil error:NULL]){
        *result=@"Cannot create project build workspace.";return nil;
    }
    NSUInteger pending=0;
    RKObjectCacheSession *cacheSession=[RKObjectCacheSession openCache:cache budget:512ull*1024*1024 evict:YES recoverPending:YES removed:&pending];
    BOOL cacheReady=cacheSession!=nil;
    report[@"cache_recovery"]=@{@"available":@(cacheReady),@"pending_directories_removed":@(pending)};
    if(cacheReady)[cache setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:NULL];
    else cache=nil;
    report[@"cache_before"]=[cacheSession stats]?:@{@"available":@NO};
    NSURL *closedURL=closedEnabled?RKClosedCacheURL():nil;
    RKObjectCacheSession *closedSession=closedEnabled?[RKObjectCacheSession openCache:closedURL budget:64ull*1024*1024 evict:YES recoverPending:YES removed:NULL]:nil;
    if(closedSession)[closedURL setResourceValue:@YES forKey:NSURLIsExcludedFromBackupKey error:NULL];
    closedStats[@"available"]=@(closedSession!=nil);
    @try {
        __block NSString *compilerHash=nil;
        int rc=stage(@"Project and compiler preflight",report,reportURL,^int{
            if(![RKSDKVersion(sdk,NULL) isEqualToString:sdkVersion]||![fm isReadableFileAtPath:[resourceDir stringByAppendingPathComponent:@"include/stddef.h"]]){
                fprintf(stderr,"SDK changed or resource headers unavailable. Reload the SDK before retrying.\n");return 2;
            }
            if(manifest[@"generated_spec"]){
                NSString *why=nil;NSDictionary *generated=RKGeneratedPrepare(project,NO,&why);
                if(!generated){fprintf(stderr,"Generated-input preflight failed: %s\n",(why?:@"Invalid generated input").UTF8String);return 2;}
                report[@"generated_inputs"]=generated;
            }
            // Advisory only: linker remains authoritative for nonstandard SDK layouts.
            if(!archive){
                NSMutableArray *sdkDeps=[NSMutableArray array];
                for(NSString *kind in @[@"frameworks",@"weak_frameworks",@"system_libraries"]){
                    for(NSString *name in manifest[kind]){
                        NSString *stem=[kind isEqual:@"system_libraries"]?[NSString stringWithFormat:@"usr/lib/lib%@",name]:
                            [NSString stringWithFormat:@"System/Library/Frameworks/%@.framework/%@",name,name];
                        NSString *tbd=[stem stringByAppendingString:@".tbd"];
                        BOOL found=[fm isReadableFileAtPath:[sdk.path stringByAppendingPathComponent:tbd]]||[fm isReadableFileAtPath:[sdk.path stringByAppendingPathComponent:stem]];
                        [sdkDeps addObject:@{@"name":name,@"kind":kind,@"standard_path":tbd,@"readable":@(found)}];
                        if(!found)fprintf(stderr,"SDK dependency not found at standard path: %s (linker will verify).\n",tbd.UTF8String);
                    }
                }
                report[@"sdk_dependency_preflight"]=sdkDeps;
            }
            compilerHash=RKFileSHA256(NSBundle.mainBundle.executableURL);
            if(!compilerHash){fprintf(stderr,"Cannot hash installed compiler binary.\n");return 2;}
            return 0;
        });
        NSMutableDictionary *audit=rc?nil:RKStartPreprocessAudit(project,sdk,sdkVersion,compilerHash,report);
        NSString *closedCompilerScope=compilerHash?RKCacheKey(@[compilerHash,sdkVersion?:@"unknown",report[@"os"]?:@"unknown"]):nil;
        closedStats[@"environment_allowed"]=@(RKClosedEnvironmentAllowed());
        NSMutableArray<NSString *> *libraries=[NSMutableArray array];
        NSMutableDictionary *libraryInfo=[NSMutableDictionary dictionary];
        if(!rc&&[manifest[@"static_libraries"] count])rc=stage(@"Validate static libraries",report,reportURL,^int{
            NSArray *relativePaths=manifest[@"static_libraries"];
            NSMutableArray *urls=[NSMutableArray arrayWithCapacity:relativePaths.count];
            for(NSString *relative in relativePaths){
                NSURL *library=RKProjectChild(project,relative,NO);
                if(!library){fprintf(stderr,"Static library missing: %s\n",relative.UTF8String);return 9;}
                [urls addObject:library];
            }
            NSUInteger failed=NSNotFound;
            NSArray *rows=RKReadFiles([urls copy],YES,report,&failed);
            if(!rows){
                NSString *relative=failed<relativePaths.count?relativePaths[failed]:@"unknown";
                fprintf(stderr,"Static library validation or hash failed: %s\n",relative.UTF8String);return 9;
            }
            // Publish in manifest order, regardless of completion order.
            for(NSUInteger i=0;i<relativePaths.count;i++){
                libraryInfo[relativePaths[i]]=rows[i];
                [libraries addObject:[urls[i] path]];
            }
            fprintf(stderr,"Static libraries verified: %lu; read workers: %u.\n",(unsigned long)rows.count,[report[@"read_batch_max_workers"] unsignedIntValue]);
            report[@"static_libraries"]=libraryInfo;
            return 0;
        });
        NSMutableDictionary<NSString *,NSString *> *objectBySource=[NSMutableDictionary dictionary];
        // Effective per-source settings: app sources use the top level; schema 2 targets may
        // override optimization, add include dirs after the shared ones and override defines.
        // Every setting ends up in the argument list that feeds the cache key.
        NSMutableArray<NSString *> *optimizationFor=[NSMutableArray array];
        NSMutableArray<NSArray *> *ppFlagsFor=[NSMutableArray array];
        NSMutableArray<NSArray *> *compileOptionsFor=[NSMutableArray array];
        __block NSString *settingsFailure=nil;
        NSString *(^includeFailure)(NSMutableArray *,NSArray *)=^NSString *(NSMutableArray *flags,NSArray *dirs){
            for(NSString *include in dirs){
                NSURL *dir=RKProjectChild(project,include,YES);
                if(!dir)return @"Include directory disappeared.";
                [flags addObjectsFromArray:@[@"-I",dir.path]];
            }
            return nil;
        };
        void (^addSettings)(NSDictionary *,NSUInteger)=^(NSDictionary *target,NSUInteger count){
            NSMutableArray *flags=[NSMutableArray array];
            NSString *failure=includeFailure(flags,manifest[@"include_dirs"]);
            if(!failure&&target[@"include_dirs"])failure=includeFailure(flags,target[@"include_dirs"]);
            NSMutableDictionary *defines=[manifest[@"defines"] mutableCopy];
            [defines addEntriesFromDictionary:target[@"defines"]?:@{}];
            for(NSString *key in [[defines allKeys] sortedArrayUsingSelector:@selector(compare:)])
                [flags addObject:[NSString stringWithFormat:@"-D%@=%@",key,defines[key]]];
            // Forced includes are expanded by the preprocessor exactly once.
            NSArray *forced=[(manifest[@"forced_includes"]?:@[]) arrayByAddingObjectsFromArray:target[@"forced_includes"]?:@[]];
            for(NSString *relative in forced){
                NSURL *header=RKProjectChild(project,relative,NO);
                if(!header){failure=@"Forced include disappeared.";break;}
                [flags addObjectsFromArray:@[@"-include",header.path]];
            }
            NSArray *options=target[@"compiler_options"]?:manifest[@"compiler_options"]?:@[];
            if(failure&&!settingsFailure)settingsFailure=failure;
            for(NSUInteger n=0;n<count;n++){
                [optimizationFor addObject:target[@"optimization"]?:manifest[@"optimization"]];
                [ppFlagsFor addObject:flags];
                [compileOptionsFor addObject:options];
            }
        };
        addSettings(@{},[sources count]);
        for(NSDictionary *target in targets)addSettings(target,[target[@"sources"] count]);
        if(settingsFailure){*result=settingsFailure;return nil;}
        NSMutableArray *comparisonKeys=[NSMutableArray array];
        NSString *compileFailure=nil;
        for(NSUInteger i=0;i<compileSources.count&&!rc;i++){@autoreleasepool {
            NSString *source=compileSources[i];
            NSArray *ppFlags=ppFlagsFor[i];
            NSArray *common=@[clang,@"-target",@"arm64-apple-ios16.0",@"-isysroot",sdk.path,@"-resource-dir",resourceDir,
                              [@"-O" stringByAppendingString:optimizationFor[i]],@"-fno-modules"];
            NSURL *input=RKProjectChild(project,source,NO);
            if(!input){compileFailure=[NSString stringWithFormat:@"Source disappeared: %@",source];break;}
            NSString *lang=RKSourceLanguage(source),*preLanguage=RKPreprocessedLanguage(lang);
            NSURL *pre=[work URLByAppendingPathComponent:[NSString stringWithFormat:@"%lu.pp",(unsigned long)i]];
            NSURL *obj=[work URLByAppendingPathComponent:[NSString stringWithFormat:@"%lu.o",(unsigned long)i]];
            NSMutableArray *langFlags=[NSMutableArray array];
            if([lang containsString:@"++"])[langFlags addObject:@"-std=c++20"];
            else if([lang isEqualToString:@"c"])[langFlags addObject:@"-std=c17"];
            if([lang hasPrefix:@"objective-c"])[langFlags addObject:@"-fobjc-arc"];
            NSArray *base=[[common arrayByAddingObjectsFromArray:langFlags] arrayByAddingObjectsFromArray:compileOptionsFor[i]];
            NSArray *preArgs=[[[base arrayByAddingObjectsFromArray:ppFlags] arrayByAddingObjectsFromArray:@[@"-E",@"-x",lang,input.path,@"-o",pre.path]] copy];
            NSURL *dep=[work URLByAppendingPathComponent:[NSString stringWithFormat:@"%lu.d",(unsigned long)i]];
            __block NSDictionary *closedSignature=nil;
            __block BOOL closedHit=NO,closedProduced=NO;
            NSDictionary *(^measureSignature)(void)=^NSDictionary *{
                NSTimeInterval started=NSProcessInfo.processInfo.systemUptime;
                NSDictionary *sig=RKClosedEnvironmentAllowed()?RKClosedSignature(project,source,lang,base,ppFlags,compileOptionsFor[i],closedCompilerScope,scanMemo,closedStats):nil;
                closedStats[@"signature_seconds"]=@([closedStats[@"signature_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-started);
                closedStats[@"signature_bytes"]=@([closedStats[@"signature_bytes"] unsignedLongLongValue]+[sig[@"bytes"] unsignedLongLongValue]);
                return sig;
            };
            rc=stage([@"Preprocess: " stringByAppendingString:source],report,reportURL,^int{
                if(closedSession&&dependencyDriverAvailable&&closedDriverAvailable){
                    double lookupStart=NSProcessInfo.processInfo.systemUptime;
                    closedSignature=measureSignature();
                    if(closedSignature){
                        closedStats[@"eligible"]=@([closedStats[@"eligible"] unsignedIntegerValue]+1);
                        if([closedSession restoreKey:closedSignature[@"key"] to:pre]){
                            NSDictionary *after=measureSignature();
                            if([after[@"key"] isEqual:closedSignature[@"key"]]){
                                BOOL match=YES;
                                // Periodically compare a restored output to ordinary Clang.
                                if([closedStats[@"hits"] unsignedIntegerValue]%64==0){
                                    closedStats[@"sample_checks"]=@([closedStats[@"sample_checks"] unsignedIntegerValue]+1);
                                    double referenceStart=NSProcessInfo.processInfo.systemUptime;
                                    closedStats[@"sample_restore_seconds"]=@([closedStats[@"sample_restore_seconds"] doubleValue]+referenceStart-lookupStart);
                                    match=RKClosedReference(preArgs,work,pre,project,sdk,resourceDir,closedSignature);
                                    closedStats[@"sample_reference_seconds"]=@([closedStats[@"sample_reference_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-referenceStart);
                                    if(!match){
                                        closedStats[@"sample_mismatches"]=@([closedStats[@"sample_mismatches"] unsignedIntegerValue]+1);
                                        closedDriverAvailable=NO; // all subsequent steps normal
                                        [NSUserDefaults.standardUserDefaults setBool:NO forKey:@"RKClosedPreprocess"];
                                        fprintf(stderr,"Closed preprocess reference mismatch; cache disabled. Build refused, retry normally.\n");
                                        return 13; // Earlier reused outputs cannot be certified.
                                    }
                                }
                                if(match){
                                    closedStats[@"hits"]=@([closedStats[@"hits"] unsignedIntegerValue]+1);
                                    closedHit=YES;fprintf(stderr,"verified closed preprocess hit\n");return 0;
                                }
                            }
                            if(![after[@"key"] isEqual:closedSignature[@"key"]]){
                                closedStats[@"input_changes"]=@([closedStats[@"input_changes"] unsignedIntegerValue]+1);
                                fprintf(stderr,"Closed preprocessing inputs changed during build; retry with stable files.\n");
                                return 13;
                            }
                            if(![fm removeItemAtURL:pre error:NULL])return 5;
                            closedSignature=nil;
                        }
                        closedStats[@"misses"]=@([closedStats[@"misses"] unsignedIntegerValue]+1);
                        if(closedSignature){
                            NSArray *restricted=[preArgs arrayByAddingObjectsFromArray:@[@"--no-default-config",@"-nostdinc",@"-MD",@"-MF",dep.path,@"-MT",@"rk-input"]];
                            int restrictedRC=invoke(restricted,NO);
                            if(!restrictedRC){
                                NSUInteger traceBudget=0;NSArray *trace=nil;
                                RKDependencyInventory(dep,project,sdk,resourceDir,&traceBudget,&trace);
                                if(RKClosedTraceMatches(closedSignature,trace)){
                                    // Cold fill: ordinary preprocessing must agree byte-for-byte.
                                    closedStats[@"cold_reference_checks"]=@([closedStats[@"cold_reference_checks"] unsignedIntegerValue]+1);
                                    BOOL match=RKClosedReference(preArgs,work,pre,project,sdk,resourceDir,closedSignature);
                                    if(match){closedProduced=YES;return 0;}
                                    closedStats[@"reference_mismatches"]=@([closedStats[@"reference_mismatches"] unsignedIntegerValue]+1);
                                    closedDriverAvailable=NO;
                                    fprintf(stderr,"Ordinary and restricted preprocessing disagree; using ordinary driver.\n");
                                    if([closedStats[@"hits"] unsignedIntegerValue]){
                                        [NSUserDefaults.standardUserDefaults setBool:NO forKey:@"RKClosedPreprocess"];
                                        return 13;
                                    }
                                }else closedStats[@"trace_rejected"]=@([closedStats[@"trace_rejected"] unsignedIntegerValue]+1);
                            }else{
                                closedStats[@"driver_fallbacks"]=@([closedStats[@"driver_fallbacks"] unsignedIntegerValue]+1);
                                closedDriverAvailable=NO;
                            }
                            [fm removeItemAtURL:pre error:NULL];[fm removeItemAtURL:dep error:NULL];
                        }
                    }else closedStats[@"bypassed"]=@([closedStats[@"bypassed"] unsignedIntegerValue]+1);
                }else if(closedEnabled)closedStats[@"bypassed"]=@([closedStats[@"bypassed"] unsignedIntegerValue]+1);
                if(!dependencyDriverAvailable)return invoke(preArgs,NO);
                NSArray *withDeps=[preArgs arrayByAddingObjectsFromArray:@[@"-MD",@"-MF",dep.path,@"-MT",@"rk-input"]];
                int status=invoke(withDeps,NO);
                if(status){
                    // Old embedded driver or unsupported depfile option: keep original path.
                    dependencyDriverAvailable=NO;
                    [fm removeItemAtURL:pre error:NULL];[fm removeItemAtURL:dep error:NULL];
                    report[@"dependency_driver_fallbacks"]=@([report[@"dependency_driver_fallbacks"] unsignedIntegerValue]+1);
                    fprintf(stderr,"Dependency capture failed; retrying original preprocess.\n");
                    return invoke(preArgs,NO);
                }
                return 0;
            });
            if(rc)break;
            NSArray *auditPaths=nil;
            NSDictionary *inventory=closedHit?nil:RKDependencyInventory(dep,project,sdk,resourceDir,&pathBudget,(audit||closedProduced)?&auditPaths:NULL);
            if(closedHit){
                // Restored bytes were previously validated with an exact real trace.
                NSArray *paths=closedSignature[@"paths"];NSMutableArray *relative=[NSMutableArray array];
                NSString *prefix=[project.path stringByAppendingString:@"/"];
                for(NSString *path in paths){if(!pathBudget||relative.count>=256)break;[relative addObject:[path substringFromIndex:prefix.length]];pathBudget--;}
                inventory=@{@"total":@(paths.count),@"project":@(paths.count),@"sdk":@0,@"toolchain":@0,@"other":@0,
                    @"project_paths":relative,@"project_paths_truncated":@(relative.count<paths.count),@"origin":@"verified_closed_cache"};
            }
            if(inventory)dependencyInventory[source]=inventory;
            NSString *depCounter=closedHit?@"dependency_units_reused":(inventory?@"dependency_units_captured":@"dependency_units_unavailable");
            report[depCounter]=@([report[depCounter] unsignedIntegerValue]+1);
            [fm removeItemAtURL:dep error:NULL];
            NSTimeInterval hashStart=NSProcessInfo.processInfo.systemUptime;
            NSString *preHash=RKFileSHA256(pre);
            report[@"preprocessed_hash_seconds"]=@([report[@"preprocessed_hash_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-hashStart);
            if(!preHash){compileFailure=@"Cannot hash preprocessed input.";break;}
            if(closedProduced){
                NSDictionary *after=measureSignature();
                if(![after[@"key"] isEqual:closedSignature[@"key"]]){
                    closedStats[@"input_changes"]=@([closedStats[@"input_changes"] unsignedIntegerValue]+1);
                    compileFailure=@"Closed preprocessing inputs changed during build. Retry with stable files.";break;
                }else if(!RKClosedTraceMatches(closedSignature,auditPaths)){
                    closedStats[@"trace_rejected"]=@([closedStats[@"trace_rejected"] unsignedIntegerValue]+1);
                }else{
                    NSString *counter=[closedSession storeKey:closedSignature[@"key"] object:pre]?@"writes":@"store_failures";
                    closedStats[counter]=@([closedStats[counter] unsignedIntegerValue]+1);
                }
            }
            if(audit)RKObservePreprocess(audit,project,source,lang,[base arrayByAddingObjectsFromArray:ppFlags],auditPaths,preHash);
            // Compile the actual bytes that were hashed, not a second read of mutable headers.
            // Cache key includes compiler binary, SDK identity, language and all relevant args.
            NSArray *keyFields=[@[@"RecompKit-object-v1",compilerHash,sdkVersion,sdk.path,lang,preLanguage,input.path,preHash] arrayByAddingObjectsFromArray:[base arrayByAddingObjectsFromArray:ppFlags]];
            NSString *key=RKCacheKey(keyFields);
            if(!key){compileFailure=@"Cannot compute object cache key.";break;}
            [comparisonKeys addObject:key];
            rc=stage([@"Object: " stringByAppendingString:source],report,reportURL,^int{
                if([cacheSession restoreKey:key to:obj]){
                    report[@"cache_hits"]=@([report[@"cache_hits"] unsignedIntegerValue]+1);
                    report[@"completed_translation_units"]=@(i+1);
                    fprintf(stderr,"cache hit\n");return 0;
                }
                report[@"cache_misses"]=@([report[@"cache_misses"] unsignedIntegerValue]+1);
                fprintf(stderr,"cache miss\n");
                NSArray *args=[base arrayByAddingObjectsFromArray:@[@"-c",@"-x",preLanguage,pre.path,@"-o",obj.path]];
                int status=invoke(args,NO);
                if(status)return status;
                NSNumber *objectSize=nil;
                if(!RKProjectChild(work,obj.lastPathComponent,NO)||
                   ![obj getResourceValue:&objectSize forKey:NSURLFileSizeKey error:NULL]||!objectSize.unsignedLongLongValue){
                    fprintf(stderr,"Compiler did not produce a nonempty regular object.\n");return 5;
                }
                if(cacheSession){
                    NSString *counter=[cacheSession storeKey:key object:obj]?@"cache_writes":@"cache_store_failures";
                    report[counter]=@([report[counter] unsignedIntegerValue]+1);
                }
                report[@"completed_translation_units"]=@(i+1);
                return 0;
            });
            [fm removeItemAtURL:pre error:NULL];
            if(!rc){
                objectBySource[source]=obj.path;
                NSUInteger checkpoint=[report[@"checkpoint_limit"] unsignedIntegerValue];
                if(checkpoint&&i+1==checkpoint){
                    report[@"stop_reason"]=@"checkpoint_test";
                    fprintf(stderr,"Checkpoint reached after %lu objects.\n",(unsigned long)(i+1));
                    saveReport(report,reportURL);rc=125;
                }
            }
        }}
        [scanMemo removeAllObjects];
        if(!rc&&!compileFailure&&comparisonKeys.count==compileSources.count){
            NSData *settings=[NSJSONSerialization dataWithJSONObject:manifest options:NSJSONWritingSortedKeys error:NULL];
            NSString *identity=settings?[[NSString alloc] initWithData:settings encoding:NSUTF8StringEncoding]:nil;
            if(identity){
                [comparisonKeys addObjectsFromArray:@[identity,report[@"os"],[report[@"detailed_stage_metrics"] stringValue],
                    [report[@"execution_policy"][@"independent_read_workers_cap"] stringValue]]];
                NSString *scope=RKCacheKey(comparisonKeys);
                if(scope)report[@"comparison_scope"]=scope;
            }
        }
        if(compileFailure){*result=compileFailure;return nil;}
        NSMutableArray<NSString *> *objects=[NSMutableArray array];
        if(!rc)for(NSString *source in sources)[objects addObject:objectBySource[source]];
        NSMutableArray<NSString *> *builtLibraries=[NSMutableArray array];
        NSMutableDictionary *builtInfo=[NSMutableDictionary dictionary];
        report[@"built_libraries"]=builtInfo;
        for(NSUInteger i=0;i<targets.count&&!rc;i++){@autoreleasepool {
            NSDictionary *target=targets[i];NSString *targetName=target[@"name"];
            NSMutableArray *members=[NSMutableArray array];
            for(NSString *source in target[@"sources"])[members addObject:objectBySource[source]];
            NSURL *output=[work URLByAppendingPathComponent:[NSString stringWithFormat:@"rk-library-%lu.a",(unsigned long)i]];
            rc=stage([@"Create static library: " stringByAppendingString:targetName],report,reportURL,^int{
                NSDictionary *info=nil;
                int status=RKCachedArchive(members,output,compilerHash,cacheSession,report,&info);
                if(!status){builtInfo[targetName]=info;[builtLibraries addObject:output.path];}
                return status;
            });
        }}
        [builtLibraries addObjectsFromArray:libraries];
        if(graphArchives.count)[builtLibraries addObjectsFromArray:graphArchives];

        NSString *name=manifest[@"name"];
        if(archive){
            NSURL *output=[work URLByAppendingPathComponent:@"product.a"];
            NSURL *candidate=[root URLByAppendingPathComponent:[NSString stringWithFormat:@"lib%@-%@-%@.a",name,manifest[@"version"],root.lastPathComponent]];
            if(!rc)rc=stage(@"Create indexed ARM64 iOS archive",report,reportURL,^int{
                NSDictionary *info=nil;int status=RKCachedArchive(objects,output,compilerHash,cacheSession,report,&info);
                if(!status)report[@"archive"]=info;
                return status;
            });
            if(!rc)rc=stage(@"Publish static library",report,reportURL,^int{
                NSURL *partial=[root URLByAppendingPathComponent:@"archive.partial"];
                if(![fm copyItemAtURL:output toURL:partial error:NULL]){[fm removeItemAtURL:partial error:NULL];return 9;}
                if(![RKFileSHA256(partial) isEqual:report[@"archive"][@"sha256"]]||
                   ![fm moveItemAtURL:partial toURL:candidate error:NULL]){
                    [fm removeItemAtURL:partial error:NULL];return 9;
                }
                report[@"archive_sha256"]=report[@"archive"][@"sha256"];return 0;
            });
            if(rc){*result=[NSString stringWithFormat:@"Archive build stopped (exit %d). Export diagnostics and retry.",rc];return nil;}
            *result=[NSString stringWithFormat:@"Static library built: %@. Export .a for use in your own projects. Cache hits %@, misses %@.",name,report[@"cache_hits"],report[@"cache_misses"]];
            RKFinishPreprocessAudit(audit);
            return candidate;
        }
        NSString *frameworkName=[name stringByAppendingPathExtension:@"framework"];
        NSURL *frameworkDir=[(publishFramework?graphFrameworkRoot:work) URLByAppendingPathComponent:frameworkName];
        NSURL *binary=[(dynamic?frameworkDir:work) URLByAppendingPathComponent:name];
        if(dynamic&&!rc&&!([fm createDirectoryAtURL:frameworkDir withIntermediateDirectories:NO attributes:nil error:NULL])){
            *result=@"Cannot create framework output directory.";return nil;
        }
        NSURL *frameworkRoot=graphFrameworkRoot?:project;
        NSArray<NSString *> *embeddedFrameworks=graphEmbedded?:manifest[@"embedded_frameworks"]?:@[];
        NSArray<NSString *> *runtimeFrameworks=graphRuntime?:manifest[@"runtime_frameworks"]?:@[];
        if(!rc&&embeddedFrameworks.count)rc=stage(@"Validate embedded frameworks",report,reportURL,^int{
            NSDictionary *details=nil;
            NSString *why=RKValidateEmbeddedFrameworks(frameworkRoot,embeddedFrameworks,&details);
            if(why){fprintf(stderr,"%s\n",why.UTF8String);return 10;}
            report[@"embedded_frameworks"]=details;
            report[@"runtime_frameworks"]=runtimeFrameworks;
            return 0;
        });
        if(!rc)rc=stage(dynamic?@"Link project ARM64 framework":@"Link project ARM64 executable",report,reportURL,^int{
            NSMutableArray *args=[@[@"ld",@"-arch",@"arm64",@"-platform_version",@"ios",@"16.0",sdkVersion,
                                      @"-syslibroot",sdk.path,@"-adhoc_codesign",@"-o",binary.path] mutableCopy];
            if(dynamic)[args addObjectsFromArray:@[@"-dylib",@"-install_name",[NSString stringWithFormat:@"@rpath/%@/%@",frameworkName,name]]];
            [args addObjectsFromArray:objects];
            [args addObjectsFromArray:builtLibraries];
            NSMutableArray<NSString *> *linkInputs=[objects mutableCopy];
            [linkInputs addObjectsFromArray:builtLibraries];
            for(NSString *relative in embeddedFrameworks){
                if([runtimeFrameworks containsObject:relative])continue;
                NSURL *dir=RKProjectChild(frameworkRoot,relative,YES);
                NSString *stem=[relative.lastPathComponent stringByDeletingPathExtension];
                NSURL *dylib=dir?[dir URLByAppendingPathComponent:stem]:nil;
                if(!dylib)return 10;
                [args addObject:dylib.path];
                [linkInputs addObject:dylib.path];
            }
            if(embeddedFrameworks.count)[args addObjectsFromArray:@[@"-rpath",dynamic?@"@loader_path/..":@"@executable_path/Frameworks"]];
            for(NSString *framework in manifest[@"frameworks"])[args addObjectsFromArray:@[@"-framework",framework]];
            for(NSString *framework in manifest[@"weak_frameworks"])[args addObjectsFromArray:@[@"-weak_framework",framework]];
            for(NSString *library in manifest[@"system_libraries"])[args addObject:[@"-l" stringByAppendingString:library]];
            [args addObjectsFromArray:@[@"-lSystem",@"-lobjc",@"-lc++"]];
            NSNumber *inputBytes=RKFileInputBytes(linkInputs);
            if(!inputBytes){fprintf(stderr,"Cannot measure link inputs.\n");return 11;}
            NSDictionary *diagnostics=RKResourceDiagnostics(work.path,inputBytes.unsignedLongLongValue);
            report[@"resource_diagnostics"]=diagnostics;
            unsigned long long freeBytes=[diagnostics[@"disk_free_bytes"] unsignedLongLongValue];
            if(diagnostics[@"disk_free_bytes"]&&freeBytes<(256ULL<<20)){
                fprintf(stderr,"Only %llu MiB free on link output volume; at least 256 MiB is required.\n",freeBytes>>20);return 11;
            }
            if(inputBytes.unsignedLongLongValue>(512ULL<<20))
                fprintf(stderr,"Warning: %llu MiB link inputs; memory pressure may cause failure.\n",inputBytes.unsignedLongLongValue>>20);
            if(diagnostics[@"disk_free_bytes"]&&freeBytes<(1ULL<<30))
                fprintf(stderr,"Warning: less than 1 GiB free on link output volume.\n");
            return invoke(args,YES);
        });
        if(dynamic){
            NSURL *candidate=[root URLByAppendingPathComponent:[NSString stringWithFormat:@"%@-%@-%@.framework.zip",name,manifest[@"version"],root.lastPathComponent]];
            NSURL *plist=[frameworkDir URLByAppendingPathComponent:@"Info.plist"];
            if(!rc)rc=stage(@"Validate project framework",report,reportURL,^int{
                NSDictionary *info=@{@"CFBundleIdentifier":manifest[@"bundle_id"],@"CFBundleName":name,
                    @"CFBundleExecutable":name,@"CFBundlePackageType":@"FMWK",@"CFBundleVersion":manifest[@"build"],
                    @"CFBundleShortVersionString":manifest[@"version"],@"MinimumOSVersion":@"16.0",
                    @"CFBundleSupportedPlatforms":@[@"iPhoneOS"]};
                NSData *p=[NSPropertyListSerialization dataWithPropertyList:info format:NSPropertyListXMLFormat_v1_0 options:0 error:NULL];
                if(!p||![p writeToURL:plist options:NSDataWritingAtomic error:NULL])return 7;
                NSDictionary *details=nil;
                NSString *why=RKValidateEmbeddedFrameworks(publishFramework?graphFrameworkRoot:work,publishFramework?[embeddedFrameworks arrayByAddingObject:frameworkName]:@[frameworkName],&details);
                if(why){fprintf(stderr,"%s\n",why.UTF8String);return 10;}
                if(![details[name][@"signed"] boolValue]){fprintf(stderr,"Framework missing ad-hoc signature command.\n");return 10;}
                report[@"framework"]=details[name];
                return 0;
            });
            if(!rc)rc=stage(@"Package project framework ZIP",report,reportURL,^int{
                NSURL *temp=[root URLByAppendingPathComponent:@"framework.partial"];
                NSString *execEntry=[frameworkName stringByAppendingPathComponent:name];
                NSString *plistEntry=[frameworkName stringByAppendingPathComponent:@"Info.plist"];
                NSNumber *bytes=RKFileInputBytes(@[binary.path,plist.path]);
                NSNumber *space=RKFreeDisk(root.path);
                if(!bytes||(space&&space.unsignedLongLongValue<bytes.unsignedLongLongValue+(1ULL<<20)))return 11;
                rk_zip_entry entries[]={{execEntry.UTF8String,binary.fileSystemRepresentation},{plistEntry.UTF8String,plist.fileSystemRepresentation}};
                if(rk_zip_store(temp.fileSystemRepresentation,entries,2)){[fm removeItemAtURL:temp error:NULL];return 8;}
                NSString *hash=RKFileSHA256(temp);
                if(!hash||![fm moveItemAtURL:temp toURL:candidate error:NULL]){
                    [fm removeItemAtURL:temp error:NULL];return 8;
                }
                report[@"framework_sha256"]=hash;return 0;
            });
            if(rc){*result=[NSString stringWithFormat:@"Framework build stopped (exit %d). Export diagnostics.",rc];return nil;}
            *result=[NSString stringWithFormat:@"Framework built: %@. Export ZIP, extract and use in an authorized app project.",name];
            RKFinishPreprocessAudit(audit);
            return candidate;
        }
        if(!rc)rc=stage(@"Validate project executable",report,reportURL,^int{
            rk_macho_info info;
            if(rk_macho_check(binary.fileSystemRepresentation,&info))return 4;
            report[@"macho"]=@{@"platform":@(info.platform),@"minos_encoded":@(info.minos),@"sdk_encoded":@(info.sdk),@"signature_command_present":@(info.has_signature)};
            return 0;
        });
        NSURL *candidate=[root URLByAppendingPathComponent:[NSString stringWithFormat:@"%@-%@-%@.ipa",name,manifest[@"version"],root.lastPathComponent]];
        if(!rc)rc=stage(@"Package project IPA",report,reportURL,^int{
            NSURL *plist=[work URLByAppendingPathComponent:@"Info.plist"];
            NSArray *orient=@[@"UIInterfaceOrientationPortrait",@"UIInterfaceOrientationLandscapeLeft",@"UIInterfaceOrientationLandscapeRight"];
            NSString *displayName=RKSelfHostManifestIdentity(manifest)&&[manifest[@"build"] integerValue]>=RK_STABLE_SELFHOST_BUILD?@"RecompKit":name;
            NSMutableDictionary *info=[@{@"CFBundleIdentifier":manifest[@"bundle_id"],@"CFBundleName":name,@"CFBundleDisplayName":displayName,
                @"CFBundleExecutable":name,@"CFBundlePackageType":@"APPL",@"CFBundleVersion":manifest[@"build"],@"CFBundleShortVersionString":manifest[@"version"],
                @"MinimumOSVersion":@"16.0",@"UIDeviceFamily":@[@1,@2],@"CFBundleSupportedPlatforms":@[@"iPhoneOS"],@"UILaunchScreen":@{},
                @"UISupportedInterfaceOrientations":orient,@"UISupportedInterfaceOrientations~ipad":[orient arrayByAddingObject:@"UIInterfaceOrientationPortraitUpsideDown"]} mutableCopy];
            // Opt-in so the app appears in Files; the default stays minimal.
            if([manifest[@"file_sharing"] boolValue])[info addEntriesFromDictionary:@{@"UIFileSharingEnabled":@YES,@"LSSupportsOpeningDocumentsInPlace":@YES}];
            NSData *p=[NSPropertyListSerialization dataWithPropertyList:info format:NSPropertyListXMLFormat_v1_0 options:0 error:NULL];
            if(!p||![p writeToURL:plist options:NSDataWritingAtomic error:NULL])return 7;
            NSString *baseName=[NSString stringWithFormat:@"Payload/%@.app/",name];
            NSString *execEntry=[baseName stringByAppendingString:name],*plistEntry=[baseName stringByAppendingString:@"Info.plist"];
            NSURL *temp=[root URLByAppendingPathComponent:@"package.partial"];
            // Resources are copied verbatim (project-relative paths) into the app bundle root.
            NSArray *resourcePaths=manifest[@"resources"]?:@[];
            const char **relative=calloc(resourcePaths.count+1,sizeof(*relative));
            if(!relative)return 8;
            for(NSUInteger i=0;i<resourcePaths.count;i++)relative[i]=[resourcePaths[i] UTF8String];
            const char *reserved[]={"Info.plist",name.UTF8String,"_CodeSignature","embedded.mobileprovision","SC_Info","Frameworks"};
            rk_resource *found=NULL;size_t foundCount=0;unsigned long long foundBytes=0;
            int resourceRc=rk_resources_collect(project.fileSystemRepresentation,relative,resourcePaths.count,reserved,6,&found,&foundCount,&foundBytes);
            free(relative);
            if(resourceRc){fprintf(stderr,"Resources rejected: unsafe, linked, reserved, duplicate or over-limit entries.\n");return 8;}
            rk_resource *fwFound=NULL;size_t fwCount=0;unsigned long long fwBytes=0;
            if(embeddedFrameworks.count){
                const char **fwRelative=calloc(embeddedFrameworks.count,sizeof(*fwRelative));
                if(!fwRelative){rk_resources_free(found,foundCount);return 8;}
                for(NSUInteger i=0;i<embeddedFrameworks.count;i++)fwRelative[i]=[embeddedFrameworks[i] UTF8String];
                int fwRc=rk_resources_collect(frameworkRoot.fileSystemRepresentation,fwRelative,embeddedFrameworks.count,NULL,0,&fwFound,&fwCount,&fwBytes);
                free(fwRelative);
                if(fwRc){rk_resources_free(found,foundCount);fprintf(stderr,"Embedded framework files rejected (links, unsafe names or over limits).\n");return 8;}
            }
            __attribute__((objc_precise_lifetime)) NSMutableArray<NSString *> *entryNames=[NSMutableArray arrayWithObjects:execEntry,plistEntry,nil];
            rk_zip_entry *entries=calloc(foundCount+fwCount+2,sizeof(*entries));
            if(!entries){rk_resources_free(found,foundCount);rk_resources_free(fwFound,fwCount);return 8;}
            entries[0]=(rk_zip_entry){execEntry.UTF8String,binary.fileSystemRepresentation};
            entries[1]=(rk_zip_entry){plistEntry.UTF8String,plist.fileSystemRepresentation};
            for(size_t i=0;i<foundCount;i++){
                [entryNames addObject:[baseName stringByAppendingString:[NSString stringWithUTF8String:found[i].name]]];
                entries[i+2]=(rk_zip_entry){entryNames.lastObject.UTF8String,found[i].path};
            }
            // Framework files keep their project-relative layout under <App>.app/Frameworks/<Name>.framework/.
            for(size_t i=0;i<fwCount;i++){
                NSString *file=[NSString stringWithUTF8String:fwFound[i].name],*mapped=nil;
                for(NSString *fw in embeddedFrameworks)if([file hasPrefix:[fw stringByAppendingString:@"/"]]){
                    mapped=[@"Frameworks/" stringByAppendingString:[fw.lastPathComponent stringByAppendingString:[file substringFromIndex:fw.length]]];break;
                }
                if(!mapped){free(entries);rk_resources_free(found,foundCount);rk_resources_free(fwFound,fwCount);return 8;}
                [entryNames addObject:[baseName stringByAppendingString:mapped]];
                entries[foundCount+2+i]=(rk_zip_entry){entryNames.lastObject.UTF8String,fwFound[i].path};
            }
            report[@"resource_files"]=@(foundCount);report[@"resource_bytes"]=@(foundBytes);
            report[@"framework_files"]=@(fwCount);report[@"framework_bytes"]=@(fwBytes);
            // rk_zip_store writes uncompressed data. Budget payload plus local/central ZIP
            // headers and names, and leave a small margin on the actual IPA output volume.
            NSNumber *baseBytes=RKFileInputBytes(@[binary.path,plist.path]);
            unsigned long long required=baseBytes.unsignedLongLongValue+foundBytes+fwBytes+(1ULL<<20);
            for(size_t i=0;i<foundCount+fwCount+2;i++)required+=76+2*strlen(entries[i].name);
            NSNumber *freeSpace=RKFreeDisk(root.path);
            NSMutableDictionary *packageDiagnostics=[@{@"required_estimated_bytes":@(required)} mutableCopy];
            if(freeSpace)packageDiagnostics[@"disk_free_bytes"]=freeSpace;
            report[@"package_resource_diagnostics"]=packageDiagnostics;
            if(!baseBytes||(freeSpace&&freeSpace.unsignedLongLongValue<required)){
                fprintf(stderr,"Cannot measure package inputs or insufficient free space on IPA output volume.\n");
                free(entries);rk_resources_free(found,foundCount);rk_resources_free(fwFound,fwCount);return 11;
            }
            int zipRc=rk_zip_store(temp.fileSystemRepresentation,entries,foundCount+fwCount+2);
            free(entries);rk_resources_free(found,foundCount);rk_resources_free(fwFound,fwCount);
            if(zipRc){[fm removeItemAtURL:temp error:NULL];return 8;}
            NSString *hash=RKFileSHA256(temp);
            if(!hash||![fm moveItemAtURL:temp toURL:candidate error:NULL]){
                [fm removeItemAtURL:temp error:NULL];return 8;
            }
            report[@"ipa_sha256"]=hash;return 0;
        });
        if(rc){*result=[NSString stringWithFormat:@"Project build stopped (exit %d). Export diagnostics; restart the app before retrying a failed link.",rc];return nil;}
        *result=[NSString stringWithFormat:@"Project built: %@. Cache hits %@, misses %@. Export and sign IPA with your usual installer.",name,report[@"cache_hits"],report[@"cache_misses"]];
        RKFinishPreprocessAudit(audit);
        return candidate;
    } @finally {
        if(closedSession)closedStats[@"cache_after"]=[closedSession stats];
        report[@"cache_after"]=RKObjectCacheStats(cache);
        NSMutableDictionary *indexStats=[[cacheSession stats] mutableCopy]?:[@{@"available":@NO} mutableCopy];
        NSDictionary *diskStats=report[@"cache_after"];
        if([indexStats[@"available"] boolValue]&&[diskStats[@"available"] boolValue]){
            indexStats[@"matches_disk"]=@([indexStats[@"bytes"] isEqual:diskStats[@"bytes"]]&&
                [indexStats[@"entries"] isEqual:diskStats[@"entries"]]);
        }
        report[@"cache_index"]=indexStats;
        [fm removeItemAtURL:work error:NULL];
    }
}

#include "rk_workspace_graph.h"
