#pragma once
#include <string.h>
#include "rk_depfile.h"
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


// Archive bytes are keyed by actual ordered member contents, not source names
// or mtimes. The writer emits deterministic ordinal member names.
static int RKCachedArchive(NSArray<NSString *> *members,NSURL *output,NSString *compilerHash,
        RKObjectCacheSession *session,NSMutableDictionary *report,NSDictionary **info){
    if(members.count<32||!session){
        report[@"archive_cache_bypasses"]=@([report[@"archive_cache_bypasses"] unsignedIntegerValue]+1);
        return RKWriteArchive(members,output,info);
    }
    NSMutableArray *fields=[@[@"RecompKit-archive-v1",compilerHash] mutableCopy];
    for(NSString *path in members){
        NSString *hash=RKFileSHA256([NSURL fileURLWithPath:path]);
        if(!hash){[fields removeAllObjects];break;}
        [fields addObject:hash];
    }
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
static NSDictionary *RKDependencyInventory(NSURL *dep,NSURL *project,NSURL *sdk,NSString *resourceDir,NSUInteger *pathBudget){
    NSURL *file=RKProjectChild(dep.URLByDeletingLastPathComponent,dep.lastPathComponent,NO);
    NSNumber *size=nil;
    if(!file||![file getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||
       !size.unsignedLongLongValue||size.unsignedLongLongValue>1024*1024)return nil;
    NSData *data=[NSData dataWithContentsOfURL:file];
    if(!data||data.length>1024*1024)return nil;
    NSMutableArray *paths=[NSMutableArray array];
    int count=RKParseDepfile(data.bytes,data.length,RKCollectDependency,(__bridge void *)paths);
    if(count<0)return nil;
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


static NSURL *RKRunProject(NSURL *project, NSURL *sdk, NSString *sdkVersion, NSURL *root,
                          NSMutableDictionary *report, NSURL *reportURL, NSString **result) {
    NSFileManager *fm=NSFileManager.defaultManager;
    NSString *diagnostic=nil;
    NSDictionary *manifest=RKLoadProjectManifest(project,&diagnostic);
    if(!manifest){*result=diagnostic?:@"Invalid manifest.";return nil;}
    report[@"manifest"]=manifest;report[@"mode"]=@"project";
    NSArray *sources=manifest[@"sources"],*targets=manifest[@"library_targets"];
    BOOL archive=[manifest[@"product_type"] isEqual:@"static_library"];
    NSMutableArray *compileSources=[sources mutableCopy];
    for(NSDictionary *target in targets)[compileSources addObjectsFromArray:target[@"sources"]];
    report[@"product_type"]=manifest[@"product_type"];
    report[@"translation_units"]=@(compileSources.count);
    report[@"completed_translation_units"]=@0;
    report[@"restart_policy"]=@"Re-run project; verified cached objects and eligible archives may be reused. Preprocess and link always run.";
    for(NSString *k in @[@"archive_cache_hits",@"archive_cache_misses",@"archive_cache_writes",@"archive_cache_store_failures",@"archive_cache_bypasses",@"dependency_units_captured",@"dependency_units_unavailable",@"dependency_driver_fallbacks"])report[k]=@0;
    NSMutableDictionary *dependencyInventory=[NSMutableDictionary dictionary];
    report[@"dependency_inventory"]=dependencyInventory;
    NSUInteger pathBudget=2048;
    __block BOOL dependencyDriverAvailable=YES;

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
    @try {
        __block NSString *compilerHash=nil;
        int rc=stage(@"Project and compiler preflight",report,reportURL,^int{
            if(![RKSDKVersion(sdk,NULL) isEqualToString:sdkVersion]||![fm isReadableFileAtPath:[resourceDir stringByAppendingPathComponent:@"include/stddef.h"]]){
                fprintf(stderr,"SDK changed or resource headers unavailable. Reload the SDK before retrying.\n");return 2;
            }
            compilerHash=RKFileSHA256(NSBundle.mainBundle.executableURL);
            if(!compilerHash){fprintf(stderr,"Cannot hash installed compiler binary.\n");return 2;}
            return 0;
        });
        NSMutableArray<NSString *> *libraries=[NSMutableArray array];
        NSMutableDictionary *libraryInfo=[NSMutableDictionary dictionary];
        if(!rc&&[manifest[@"static_libraries"] count])rc=stage(@"Validate static libraries",report,reportURL,^int{
            for(NSString *relative in manifest[@"static_libraries"]){
                NSURL *library=RKProjectChild(project,relative,NO);
                unsigned count=0;
                if(!library||rk_archive_check(library.fileSystemRepresentation,&count)){
                    fprintf(stderr,"Unsupported or invalid indexed ARM64 iOS archive: %s\n",relative.UTF8String);return 9;
                }
                NSString *hash=RKFileSHA256(library);
                if(!hash)return 9;
                libraryInfo[relative]=@{@"sha256":hash,@"objects":@(count)};
                [libraries addObject:library.path];
            }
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
            rc=stage([@"Preprocess: " stringByAppendingString:source],report,reportURL,^int{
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
            NSDictionary *inventory=RKDependencyInventory(dep,project,sdk,resourceDir,&pathBudget);
            if(inventory)dependencyInventory[source]=inventory;
            NSString *depCounter=inventory?@"dependency_units_captured":@"dependency_units_unavailable";
            report[depCounter]=@([report[depCounter] unsignedIntegerValue]+1);
            [fm removeItemAtURL:dep error:NULL];
            NSTimeInterval hashStart=NSProcessInfo.processInfo.systemUptime;
            NSString *preHash=RKFileSHA256(pre);
            report[@"preprocessed_hash_seconds"]=@([report[@"preprocessed_hash_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-hashStart);
            if(!preHash){compileFailure=@"Cannot hash preprocessed input.";break;}
            // Compile the actual bytes that were hashed, not a second read of mutable headers.
            // Cache key includes compiler binary, SDK identity, language and all relevant args.
            NSArray *keyFields=[@[@"RecompKit-object-v1",compilerHash,sdkVersion,sdk.path,lang,preLanguage,input.path,preHash] arrayByAddingObjectsFromArray:[base arrayByAddingObjectsFromArray:ppFlags]];
            NSString *key=RKCacheKey(keyFields);
            if(!key){compileFailure=@"Cannot compute object cache key.";break;}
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
            return candidate;
        }
        NSURL *binary=[work URLByAppendingPathComponent:name];
        NSArray<NSString *> *embeddedFrameworks=manifest[@"embedded_frameworks"]?:@[];
        if(!rc&&embeddedFrameworks.count)rc=stage(@"Validate embedded frameworks",report,reportURL,^int{
            NSDictionary *details=nil;
            NSString *why=RKValidateEmbeddedFrameworks(project,embeddedFrameworks,&details);
            if(why){fprintf(stderr,"%s\n",why.UTF8String);return 10;}
            report[@"embedded_frameworks"]=details;
            return 0;
        });
        if(!rc)rc=stage(@"Link project ARM64 executable",report,reportURL,^int{
            NSMutableArray *args=[@[@"ld",@"-arch",@"arm64",@"-platform_version",@"ios",@"16.0",sdkVersion,
                                      @"-syslibroot",sdk.path,@"-adhoc_codesign",@"-o",binary.path] mutableCopy];
            [args addObjectsFromArray:objects];
            [args addObjectsFromArray:builtLibraries];
            NSMutableArray<NSString *> *linkInputs=[objects mutableCopy];
            [linkInputs addObjectsFromArray:builtLibraries];
            for(NSString *relative in embeddedFrameworks){
                NSURL *dir=RKProjectChild(project,relative,YES);
                NSString *stem=[relative.lastPathComponent stringByDeletingPathExtension];
                NSURL *dylib=dir?[dir URLByAppendingPathComponent:stem]:nil;
                if(!dylib)return 10;
                [args addObject:dylib.path];
                [linkInputs addObject:dylib.path];
            }
            if(embeddedFrameworks.count)[args addObjectsFromArray:@[@"-rpath",@"@executable_path/Frameworks"]];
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
            NSMutableDictionary *info=[@{@"CFBundleIdentifier":manifest[@"bundle_id"],@"CFBundleName":name,@"CFBundleDisplayName":name,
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
                int fwRc=rk_resources_collect(project.fileSystemRepresentation,fwRelative,embeddedFrameworks.count,NULL,0,&fwFound,&fwCount,&fwBytes);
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
        return candidate;
    } @finally {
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
