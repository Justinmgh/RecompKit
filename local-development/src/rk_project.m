#import "rk_project.h"
#include "rk_resources.h"
#include "rk_framework.h"
#include <stdlib.h>
#import <CommonCrypto/CommonDigest.h>
#import <CoreFoundation/CoreFoundation.h>
#include <stdio.h>
#include <stdint.h>
#include <limits.h>
#include <sys/stat.h>
#include <errno.h>

static BOOL Match(id value, NSString *pattern, NSUInteger max) {
    if (![value isKindOfClass:NSString.class] || ![value length] || [value length]>max) return NO;
    NSRegularExpression *regex=[NSRegularExpression regularExpressionWithPattern:pattern options:0 error:NULL];
    return [regex numberOfMatchesInString:value options:0 range:NSMakeRange(0,[value length])]==1;
}
static BOOL Relative(id value) {
    if (![value isKindOfClass:NSString.class] || ![value length] || [value length]>512) return NO;
    NSString *s=value;
    if ([s rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location!=NSNotFound ||
        [s containsString:@"\\"] || [s containsString:@":"]) return NO;
    for (NSString *part in [s componentsSeparatedByString:@"/"])
        if (!part.length || [part isEqualToString:@"."] || [part isEqualToString:@".."]) return NO;
    return YES;
}
NSURL *RKProjectChild(NSURL *root, NSString *relative, BOOL directory) {
    if (!root.isFileURL || !Relative(relative)) return nil;
    // Reject links at each relative component, including intermediate directories.
    NSURL *url=root;
    NSArray *parts=[relative componentsSeparatedByString:@"/"];
    for (NSUInteger i=0;i<parts.count;i++) {
        url=[url URLByAppendingPathComponent:parts[i]];
        struct stat st;
        if (lstat(url.path.fileSystemRepresentation,&st)!=0) return nil;
        BOOL needDirectory=(i+1<parts.count)||directory;
        if (needDirectory?!S_ISDIR(st.st_mode):!S_ISREG(st.st_mode)) return nil;
    }
    return url;
}
// A terminal report is atomically published by runBuild. A missing, malformed
// or running snapshot cannot establish completion; retain those diagnostics.
static NSDate *RKFinishedBuildDate(NSURL *builds, NSString *name) {
    struct stat st;
    if(!builds.isFileURL||lstat(builds.fileSystemRepresentation,&st)!=0||!S_ISDIR(st.st_mode))return nil;
    if(!Match(name,@"\\A[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{12}\\z",36))return nil;
    NSURL *run=RKProjectChild(builds,name,YES);
    NSURL *report=run?RKProjectChild(run,@"report.json",NO):nil;
    if(!report||lstat(report.fileSystemRepresentation,&st)!=0||!S_ISREG(st.st_mode)||
       st.st_size<=0||st.st_size>16*1024*1024)return nil;
    NSData *data=[NSData dataWithContentsOfURL:report options:0 error:NULL];
    id record=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
    if(![record isKindOfClass:NSDictionary.class]||
       ![record[@"schema"] isEqual:@1]||
       CFGetTypeID((__bridge CFTypeRef)record[@"schema"])==CFBooleanGetTypeID()||
       ![record[@"steps"] isKindOfClass:NSArray.class]||
       ![record[@"summary"] isKindOfClass:NSString.class]||
       ![@[@"passed_project_build",@"passed_build_suite",@"failed",@"stopped"] containsObject:record[@"status"]?:NSNull.null])return nil;
    NSDate *date=nil;
    return [report getResourceValue:&date forKey:NSURLContentModificationDateKey error:NULL]?date:nil;
}
NSArray<NSString *> *RKOldBuildFolders(NSURL *builds, NSUInteger keep, NSString *protectedName) {
    struct stat st;
    if(!builds.isFileURL||lstat(builds.fileSystemRepresentation,&st)!=0||!S_ISDIR(st.st_mode))return @[];
    NSArray<NSURL *> *children=[NSFileManager.defaultManager contentsOfDirectoryAtURL:builds includingPropertiesForKeys:nil options:0 error:NULL];
    NSMutableDictionary<NSString *,NSDate *> *dates=[NSMutableDictionary dictionary];
    for(NSURL *child in children){
        // Each report may be several MiB; release its data and parsed JSON per folder.
        @autoreleasepool {
            NSDate *date=RKFinishedBuildDate(builds,child.lastPathComponent);
            if(date)dates[child.lastPathComponent]=date;
        }
    }
    NSArray<NSString *> *sorted=[dates.allKeys sortedArrayUsingComparator:^NSComparisonResult(NSString *a,NSString *b){
        NSComparisonResult order=[dates[b] compare:dates[a]];
        return order==NSOrderedSame?[a compare:b options:NSLiteralSearch]:order;
    }];
    NSMutableArray<NSString *> *old=[NSMutableArray array];
    for(NSUInteger i=keep;i<sorted.count;i++){
        if(![sorted[i] isEqualToString:protectedName])[old addObject:sorted[i]];
    }
    return old;
}
BOOL RKDeleteFinishedBuildFolder(NSURL *builds, NSString *name) {
    // Revalidate immediately before deleting; caller must also recheck retention
    // eligibility while the serial builder is idle.
    if(!RKFinishedBuildDate(builds,name))return NO;
    NSURL *run=RKProjectChild(builds,name,YES);
    return run&&[NSFileManager.defaultManager removeItemAtURL:run error:NULL];
}
NSString *RKSourceLanguage(NSString *source) {
    return @{@"c":@"c",@"cc":@"c++",@"cpp":@"c++",@"cxx":@"c++",@"m":@"objective-c",@"mm":@"objective-c++"}[source.pathExtension.lowercaseString];
}
NSString *RKPreprocessedLanguage(NSString *language) {
    return @{@"c":@"cpp-output",@"c++":@"c++-cpp-output",@"objective-c":@"objective-c-cpp-output",@"objective-c++":@"objective-c++-cpp-output"}[language];
}
// Shared by the top level and (schema 2) library targets. Returns an error or nil.
static NSString *CheckIncludes(id includes, NSURL *root) {
    if (![includes isKindOfClass:NSArray.class] || [includes count]>128)
        return @"include_dirs must be an array of up to 128 directories.";
    for (id path in includes) if (!RKProjectChild(root,path,YES))
        return [NSString stringWithFormat:@"Invalid or missing include directory: %@",path];
    return nil;
}
static NSString *CheckDefines(id defines) {
    if (![defines isKindOfClass:NSDictionary.class] || [defines count]>128)
        return @"defines must be an object with up to 128 entries.";
    for (id key in defines) {
        id v=defines[key];
        if (!Match(key,@"\\A[A-Za-z_][A-Za-z0-9_]*\\z",128) || ![v isKindOfClass:NSString.class] ||
            [v length]>1024 || [v rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location!=NSNotFound)
            return @"Invalid macro name or value (use strings).";
    }
    return nil;
}
// Structured schema-2 settings only; never accept arbitrary compiler flags.
static NSString *CheckForcedIncludes(id paths, NSURL *root) {
    if(![paths isKindOfClass:NSArray.class]||[paths count]>32)
        return @"forced_includes must list up to 32 project-relative files.";
    NSMutableSet *seen=[NSMutableSet set];
    for(id path in paths){
        if(!Relative(path)||!RKProjectChild(root,path,NO)||[seen containsObject:[path lowercaseString]])
            return @"Invalid, linked, missing or duplicate forced include.";
        [seen addObject:[path lowercaseString]];
    }
    return nil;
}
static NSString *CheckCompilerOptions(id options) {
    NSSet *allowed=[NSSet setWithArray:@[@"-fno-strict-aliasing",@"-fwrapv",@"-fno-omit-frame-pointer",@"-ffp-contract=off",@"-march=armv8.2-a",@"-fPIC"]];
    if(![options isKindOfClass:NSArray.class]||[options count]>allowed.count)
        return @"compiler_options must be a bounded allowlisted array.";
    NSMutableSet *seen=[NSMutableSet set];
    for(id option in options){
        if(![option isKindOfClass:NSString.class]||![allowed containsObject:option]||[seen containsObject:option])
            return @"Unsupported or duplicate compiler option.";
        [seen addObject:option];
    }
    return nil;
}
static BOOL ValidOptimization(id optimization) {
    return [optimization isKindOfClass:NSString.class] && [@[@"0",@"1",@"2",@"3",@"s",@"z"] containsObject:optimization];
}
static NSDictionary *Reject(NSString **diagnostic, NSString *reason) {
    if (diagnostic) *diagnostic=reason;
    return nil;
}
#include "rk_graph.h"
static NSString *RKGraphManifest(NSURL *root,NSDictionary *d,BOOL v2,BOOL app){
    id targets=d[@"workspace_targets"],links=d[@"workspace_links"],runtime=d[@"workspace_runtime"];
    if(!targets&&!links&&!runtime)return nil;
    if(!v2||!app||![targets isKindOfClass:NSArray.class]||[targets count]<1||[targets count]>16||
       ![links isKindOfClass:NSArray.class]||[links count]>16||
       (runtime&&(![runtime isKindOfClass:NSArray.class]||[runtime count]>16)))
        return @"Workspace requires a schema 2 app, 1–16 targets and explicit links.";
    NSMutableArray *names=[NSMutableArray array];NSMutableSet *folded=[NSMutableSet set];
    for(id row in targets){
        if(![row isKindOfClass:NSDictionary.class]||[row count]!=2||
            !Match(row[@"name"],@"\\A[A-Za-z][A-Za-z0-9_-]*\\z",64)||
            ![row[@"depends_on"] isKindOfClass:NSArray.class]||[row[@"depends_on"] count]>16)
            return @"Invalid workspace target record.";
        NSString *name=row[@"name"];
        if([folded containsObject:name.lowercaseString]||[name caseInsensitiveCompare:d[@"name"]]==NSOrderedSame)
            return @"Workspace product names must be distinct.";
        [folded addObject:name.lowercaseString];[names addObject:name];
        NSURL *child=RKProjectChild(root,[@"modules/" stringByAppendingString:name],YES);
        if(!child||!RKProjectChild(child,@"recompkit.json",NO))return @"Missing regular workspace module manifest.";
    }
    uint32_t masks[16]={0},roots=0;unsigned order[16];
    for(NSUInteger i=0;i<names.count;i++)for(id item in targets[i][@"depends_on"]){
        NSUInteger j=[names indexOfObject:item];
        if(j==NSNotFound||(masks[i]&(1u<<j)))return @"Unknown or duplicate workspace dependency.";
        masks[i]|=1u<<j;
    }
    for(id item in [links arrayByAddingObjectsFromArray:runtime?:@[]]){
        NSUInteger j=[names indexOfObject:item];
        if(j==NSNotFound||(roots&(1u<<j)))return @"Unknown or duplicate workspace root link.";
        roots|=1u<<j;
    }
    int rc=RKGraphOrder((unsigned)names.count,masks,roots,order);
    return rc==3?@"Workspace has a dependency cycle.":(rc?@"Workspace has unreachable or invalid targets.":nil);
}
NSString *RKValidateEmbeddedFrameworks(NSURL *root, NSArray<NSString *> *relative, NSDictionary **details) {
    NSMutableDictionary *info=[NSMutableDictionary dictionary];
    if(relative.count>16)return @"Too many embedded frameworks.";
    NSMutableArray<NSString *> *stems=[NSMutableArray array];
    NSMutableSet<NSString *> *foldedStems=[NSMutableSet set];
    NSMutableArray<NSArray *> *dependencies=[NSMutableArray array];
    for(NSString *path in relative){
        NSURL *dir=RKProjectChild(root,path,YES);
        NSString *stem=[path.lastPathComponent stringByDeletingPathExtension];
        if(!dir||![path.pathExtension isEqualToString:@"framework"]||[foldedStems containsObject:stem.lowercaseString])
            return [NSString stringWithFormat:@"Invalid, linked, missing or duplicate embedded framework: %@",path];
        rk_dylib_info dylib;
        int rc=rk_framework_check(dir.fileSystemRepresentation,&dylib);
        static NSString *const reasons[]={@"unreadable or malformed framework layout",@"not a thin arm64 iOS dylib (fat, executable or other architecture)",@"not built for the iOS device platform",@"requires a newer iOS than 16.0",@"malformed Mach-O",@"missing or wrong install name (expected @rpath/<Name>.framework/<Name>)",@"too many dependent libraries"};
        if(rc)return [NSString stringWithFormat:@"%@: %@.",path,rc>=1&&rc<=7?reasons[rc-1<0?0:rc-1]:@"invalid"];
        NSData *data=[NSData dataWithContentsOfURL:[dir URLByAppendingPathComponent:@"Info.plist"] options:0 error:NULL];
        id plist=data?[NSPropertyListSerialization propertyListWithData:data options:NSPropertyListImmutable format:NULL error:NULL]:nil;
        if(![plist isKindOfClass:NSDictionary.class]||![plist[@"CFBundleExecutable"] isEqual:stem]||![plist[@"CFBundlePackageType"] isEqual:@"FMWK"])
            return [NSString stringWithFormat:@"%@: Info.plist must be a plist with CFBundleExecutable=%@ and CFBundlePackageType=FMWK.",path,stem];
        NSMutableArray *deps=[NSMutableArray array];
        for(unsigned i=0;i<dylib.dep_count;i++)[deps addObject:@(dylib.deps[i])];
        [stems addObject:stem];[foldedStems addObject:stem.lowercaseString];[dependencies addObject:deps];
        info[stem]=@{@"path":path,@"install_name":@(dylib.install_name),@"minos":@(dylib.minos),@"signed":@(dylib.has_signature!=0),@"dependencies":deps};
    }
    const char *names[16];
    for(NSUInteger i=0;i<stems.count;i++)names[i]=stems[i].UTF8String;
    for(NSUInteger i=0;i<stems.count;i++)for(NSString *dep in dependencies[i])
        if(!rk_framework_dep_ok(dep.UTF8String,names,stems.count))
            return [NSString stringWithFormat:@"%@ depends on %@, which is neither a system library nor another embedded framework. Add that framework or use a static build.",stems[i],dep];
    // Validate the entire bundle tree, not just its executable and plist,
    // before spending time compiling or linking.
    if(relative.count){
        const char *paths[16];
        for(NSUInteger i=0;i<relative.count;i++)paths[i]=relative[i].UTF8String;
        rk_resource *found=NULL;size_t count=0;
        int rc=rk_resources_collect(root.fileSystemRepresentation,paths,relative.count,NULL,0,&found,&count,NULL);
        rk_resources_free(found,count);
        if(rc)return @"Embedded frameworks contain unsafe, linked, colliding or over-limit files.";
    }
    if(details)*details=info;
    return nil;
}
NSDictionary *RKLoadProjectManifest(NSURL *root, NSString **diagnostic) {
    if (diagnostic) *diagnostic=nil;
    NSURL *url=RKProjectChild(root,@"recompkit.json",NO);
    if (!url) return Reject(diagnostic,@"Missing regular recompkit.json in project folder.");
    NSNumber *size=nil;
    if (![url getResourceValue:&size forKey:NSURLFileSizeKey error:NULL] || size.unsignedLongLongValue>1024*1024)
        return Reject(diagnostic,@"Manifest exceeds 1 MiB or is unreadable.");
    NSData *data=[NSData dataWithContentsOfURL:url options:0 error:NULL];
    return RKValidateProjectManifestData(root,data,diagnostic);
}
NSDictionary *RKValidateProjectManifestData(NSURL *root,NSData *data,NSString **diagnostic) {
    if(diagnostic)*diagnostic=nil;
    if(!data||data.length>1024*1024)return Reject(diagnostic,@"Manifest exceeds 1 MiB or is unreadable.");
    id input=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
    if (![input isKindOfClass:NSDictionary.class]) return Reject(diagnostic,@"Manifest must be a JSON object.");
    NSDictionary *d=input;
    NSSet *allowed=[NSSet setWithArray:@[@"schema",@"name",@"bundle_id",@"version",@"build",@"sources",@"include_dirs",@"defines",@"optimization",@"frameworks",@"static_libraries",@"product_type",@"library_targets",@"resources",@"embedded_frameworks",@"runtime_frameworks",@"workspace_targets",@"workspace_links",@"workspace_runtime",@"file_sharing",@"forced_includes",@"compiler_options",@"system_libraries",@"weak_frameworks",@"generated_spec"]];
    for (NSString *key in d) if (![allowed containsObject:key])
        return Reject(diagnostic,[NSString stringWithFormat:@"Unsupported manifest key: %@",key]);
    if (![d[@"schema"] isKindOfClass:NSNumber.class] || CFGetTypeID((__bridge CFTypeRef)d[@"schema"])==CFBooleanGetTypeID() || (![d[@"schema"] isEqual:@1] && ![d[@"schema"] isEqual:@2]))
        return Reject(diagnostic,@"Manifest schema must be 1 or 2.");
    BOOL v2=[d[@"schema"] isEqual:@2];
    if(d[@"generated_spec"]&&(!v2||![d[@"generated_spec"] isEqual:@"generated-spec.json"]||!RKProjectChild(root,@"generated-spec.json",NO)))
        return Reject(diagnostic,@"generated_spec requires schema 2 and a regular generated-spec.json.");
    if(!v2&&(d[@"forced_includes"]||d[@"compiler_options"]||d[@"system_libraries"]||d[@"weak_frameworks"]))
        return Reject(diagnostic,@"Extended compiler and linker settings require schema 2.");
    if (!Match(d[@"name"],@"\\A[A-Za-z][A-Za-z0-9_-]*\\z",64) ||
        !Match(d[@"bundle_id"],@"\\A[A-Za-z0-9-]+(?:\\.[A-Za-z0-9-]+)+\\z",128))
        return Reject(diagnostic,@"Invalid name or reverse-DNS bundle_id.");
    if([@[@"dev.recompkit.builder",@"dev.recompkit.localtest"] containsObject:[d[@"bundle_id"] lowercaseString]])
        return Reject(diagnostic,@"Reserved RecompKit bundle identifier.");
    id version=d[@"version"]?:@"1.0", build=d[@"build"]?:@"1";
    if (!Match(version,@"\\A[0-9]+(?:\\.[0-9]+){1,2}\\z",20) || !Match(build,@"\\A[1-9][0-9]{0,8}\\z",9))
        return Reject(diagnostic,@"Invalid version or build.");
    id product=d[@"product_type"]?:@"app";
    if(![@[@"app",@"static_library",@"framework"] containsObject:product])
        return Reject(diagnostic,@"product_type must be app, static_library or framework.");
    BOOL archive=[product isEqual:@"static_library"];
    BOOL dynamic=[product isEqual:@"framework"];
    if(dynamic&&!v2)return Reject(diagnostic,@"framework requires schema 2.");
    NSString *graphError=RKGraphManifest(root,d,v2,!archive&&!dynamic);
    if(graphError)return Reject(diagnostic,graphError);
    NSArray *sources=d[@"sources"];
    if (![sources isKindOfClass:NSArray.class] || !sources.count || sources.count>(archive?512:2048))
        return Reject(diagnostic,@"sources must list 1–2048 app sources or 1–512 standalone archive sources.");
    NSMutableSet *seen=[NSMutableSet set];
    for (id source in sources) {
        if (!Relative(source) || !RKSourceLanguage(source) || !RKProjectChild(root,source,NO) || [seen containsObject:source])
            return Reject(diagnostic,[NSString stringWithFormat:@"Invalid, missing, linked or duplicate source: %@",source]);
        [seen addObject:source];
    }
    NSArray *targets=d[@"library_targets"]?:@[];
    if(![targets isKindOfClass:NSArray.class]||targets.count>32||(archive&&targets.count))
        return Reject(diagnostic,@"library_targets requires an app and at most 32 entries.");
    NSMutableSet *targetNames=[NSMutableSet set];
    for(id item in targets){
        if(![item isKindOfClass:NSDictionary.class]||(!v2&&[item count]!=2))
            return Reject(diagnostic,@"Each library target must have only name and sources (per-target settings require schema 2).");
        NSSet *targetKeys=[NSSet setWithArray:@[@"name",@"sources",@"include_dirs",@"defines",@"optimization",@"forced_includes",@"compiler_options"]];
        for(NSString *key in item)if(![targetKeys containsObject:key])
            return Reject(diagnostic,[NSString stringWithFormat:@"Unsupported library target key: %@",key]);
        if(item[@"include_dirs"]){NSString *why=CheckIncludes(item[@"include_dirs"],root);if(why)return Reject(diagnostic,why);}
        if(item[@"defines"]){NSString *why=CheckDefines(item[@"defines"]);if(why)return Reject(diagnostic,why);}
        if(item[@"forced_includes"]){NSString *why=CheckForcedIncludes(item[@"forced_includes"],root);if(why)return Reject(diagnostic,why);}
        if(item[@"compiler_options"]){NSString *why=CheckCompilerOptions(item[@"compiler_options"]);if(why)return Reject(diagnostic,why);}
        if(item[@"optimization"]&&!ValidOptimization(item[@"optimization"]))
            return Reject(diagnostic,@"Target optimization must be 0, 1, 2, 3, s or z as a string.");
        id targetName=item[@"name"],targetSources=item[@"sources"];
        if(!Match(targetName,@"\\A[A-Za-z][A-Za-z0-9_-]*\\z",64)||
           [targetNames containsObject:[targetName lowercaseString]]||
           ![targetSources isKindOfClass:NSArray.class]||![targetSources count]||[targetSources count]>512||[targetSources count]>2048-seen.count)
            return Reject(diagnostic,@"Invalid library target name, duplicate name or archive member limit (512) or total app source limit (2048).");
        [targetNames addObject:[targetName lowercaseString]];
        for(id source in targetSources){
            if(!Relative(source)||!RKSourceLanguage(source)||!RKProjectChild(root,source,NO)||[seen containsObject:source])
                return Reject(diagnostic,@"Invalid, linked or duplicate library target source.");
            [seen addObject:source];
        }
    }
    NSArray *includes=d[@"include_dirs"]?:@[];
    NSString *why=CheckIncludes(includes,root);
    if (why) return Reject(diagnostic,why);
    NSDictionary *defines=d[@"defines"]?:@{};
    why=CheckDefines(defines);
    if (why) return Reject(diagnostic,why);
    id optimization=d[@"optimization"]?:@"1";
    if (!ValidOptimization(optimization))
        return Reject(diagnostic,@"optimization must be 0, 1, 2, 3, s or z as a string.");
    NSArray *forced=d[@"forced_includes"]?:@[];
    why=CheckForcedIncludes(forced,root);
    if(why)return Reject(diagnostic,why);
    why=CheckCompilerOptions(d[@"compiler_options"]?:@[]);
    if(why)return Reject(diagnostic,why);
    // Library targets append forced includes in declaration order. The
    // effective list must stay within the same bound and be duplicate-free.
    for(NSDictionary *target in targets){
        NSArray *effective=[forced arrayByAddingObjectsFromArray:target[@"forced_includes"]?:@[]];
        why=CheckForcedIncludes(effective,root);
        if(why)return Reject(diagnostic,why);
    }
    NSArray *frameworks=d[@"frameworks"]?:(archive?@[]:@[@"UIKit",@"Foundation"]);
    if (![frameworks isKindOfClass:NSArray.class] || frameworks.count>32||(archive&&frameworks.count))
        return Reject(diagnostic,@"frameworks must be an array of up to 32 SDK framework names.");
    for (id name in frameworks) if (!Match(name,@"\\A[A-Za-z][A-Za-z0-9_]*\\z",64))
        return Reject(diagnostic,@"Invalid SDK framework name.");
    if(archive&&(d[@"system_libraries"]||d[@"weak_frameworks"]))
        return Reject(diagnostic,@"Extended linker settings require an app manifest.");
    NSArray *systems=d[@"system_libraries"]?:@[];
    NSSet *allowedSystems=[NSSet setWithArray:@[@"z",@"bz2",@"sqlite3",@"iconv",@"xml2",@"resolv"]];
    if(![systems isKindOfClass:NSArray.class]||systems.count>allowedSystems.count)
        return Reject(diagnostic,@"system_libraries must list allowlisted SDK library names.");
    NSMutableSet *seenSystems=[NSMutableSet set];
    for(id library in systems){
        if(![library isKindOfClass:NSString.class]||![allowedSystems containsObject:library]||[seenSystems containsObject:library])
            return Reject(diagnostic,@"Unsupported or duplicate SDK system library.");
        [seenSystems addObject:library];
    }
    NSArray *weak=d[@"weak_frameworks"]?:@[];
    if(![weak isKindOfClass:NSArray.class]||weak.count>32||frameworks.count+weak.count>32)
        return Reject(diagnostic,@"Strong and weak SDK frameworks are limited to 32 combined.");
    NSMutableSet *seenFrameworks=[NSMutableSet set];
    for(NSString *framework in frameworks)[seenFrameworks addObject:framework.lowercaseString];
    for(id framework in weak){
        if(!Match(framework,@"\\A[A-Za-z][A-Za-z0-9_]*\\z",64)||[seenFrameworks containsObject:[framework lowercaseString]])
            return Reject(diagnostic,@"Invalid, duplicate or already strong-linked weak framework.");
        [seenFrameworks addObject:[framework lowercaseString]];
    }
    NSArray *libraries=d[@"static_libraries"]?:@[];
    NSUInteger libraryLimit=v2?256:128;
    if(![libraries isKindOfClass:NSArray.class]||libraries.count>libraryLimit||(archive&&libraries.count))
        return Reject(diagnostic,[NSString stringWithFormat:@"static_libraries must list up to %lu relative .a paths for this schema.",(unsigned long)libraryLimit]);
    for(id library in libraries){
        if(!Relative(library)||![[[library pathExtension] lowercaseString] isEqualToString:@"a"]||!RKProjectChild(root,library,NO))
            return Reject(diagnostic,[NSString stringWithFormat:@"Invalid or missing static library: %@",library]);
    }
    NSArray *resources=d[@"resources"]?:@[];
    if(d[@"resources"]&&(!v2||archive||dynamic))return Reject(diagnostic,@"resources require an app manifest with schema 2.");
    if(![resources isKindOfClass:NSArray.class]||resources.count>64)
        return Reject(diagnostic,@"resources must list up to 64 relative files or directories.");
    NSMutableSet *resourceSeen=[NSMutableSet set];
    for(id item in resources){
        if(!Relative(item)||[resourceSeen containsObject:[item lowercaseString]]||
           !(RKProjectChild(root,item,NO)||RKProjectChild(root,item,YES)))
            return Reject(diagnostic,[NSString stringWithFormat:@"Invalid, linked, missing or duplicate resource: %@",item]);
        [resourceSeen addObject:[item lowercaseString]];
    }
    if(resources.count){
        const char *relative[64];
        for(NSUInteger i=0;i<resources.count;i++)relative[i]=[resources[i] UTF8String];
        const char *reserved[]={"Info.plist",[d[@"name"] UTF8String],"_CodeSignature","embedded.mobileprovision","SC_Info","Frameworks"};
        rk_resource *found=NULL;size_t foundCount=0;
        int rc=rk_resources_collect(root.fileSystemRepresentation,relative,resources.count,reserved,6,&found,&foundCount,NULL);
        rk_resources_free(found,foundCount);
        if(rc)return Reject(diagnostic,@"Resources contain unsafe names, links, collisions or exceed limits.");
    }
    NSArray *embedded=d[@"embedded_frameworks"]?:@[];
    if(d[@"embedded_frameworks"]&&(!v2||archive||dynamic))return Reject(diagnostic,@"embedded_frameworks require an app manifest with schema 2.");
    if(![embedded isKindOfClass:NSArray.class]||embedded.count>16)
        return Reject(diagnostic,@"embedded_frameworks must list up to 16 relative <Name>.framework directories.");
    for(id item in embedded)if(!Relative(item))return Reject(diagnostic,@"Invalid embedded framework path.");
    if(embedded.count){
        NSString *why=RKValidateEmbeddedFrameworks(root,embedded,NULL);
        if(why)return Reject(diagnostic,why);
    }
    id runtime=d[@"runtime_frameworks"];
    if(runtime){
        if(!v2||archive||dynamic||![runtime isKindOfClass:NSArray.class]||[runtime count]>embedded.count)
            return Reject(diagnostic,@"runtime_frameworks requires an app and a subset of embedded_frameworks.");
        NSMutableSet *seenRuntime=[NSMutableSet set];
        for(id item in runtime){
            if(!Relative(item)||![embedded containsObject:item]||[seenRuntime containsObject:item])
                return Reject(diagnostic,@"Invalid or duplicate runtime-only framework.");
            [seenRuntime addObject:item];
        }
    }
    id sharing=d[@"file_sharing"];
    if(sharing&&(!v2||archive||dynamic||![sharing isKindOfClass:NSNumber.class]||CFGetTypeID((__bridge CFTypeRef)sharing)!=CFBooleanGetTypeID()))
        return Reject(diagnostic,@"file_sharing must be a boolean in an app manifest with schema 2.");
    NSMutableDictionary *normalized=[@{@"schema":v2?@2:@1,@"name":d[@"name"],@"bundle_id":d[@"bundle_id"],@"version":version,@"build":build,
             @"sources":sources,@"include_dirs":includes,@"defines":defines,@"optimization":optimization,@"frameworks":frameworks,@"static_libraries":libraries,@"product_type":product,@"library_targets":targets,@"resources":resources,@"embedded_frameworks":embedded,@"file_sharing":@([sharing boolValue])} mutableCopy];
    for(NSString *key in @[@"forced_includes",@"compiler_options",@"system_libraries",@"weak_frameworks",@"generated_spec",@"runtime_frameworks",@"workspace_targets",@"workspace_links",@"workspace_runtime"])
        if(d[key])normalized[key]=d[key];
    return normalized;
}
static NSString *Hex(unsigned char *bytes) {
    NSMutableString *hex=[NSMutableString stringWithCapacity:CC_SHA256_DIGEST_LENGTH*2];
    for (NSUInteger i=0;i<CC_SHA256_DIGEST_LENGTH;i++) [hex appendFormat:@"%02x",bytes[i]];
    return hex;
}
NSString *RKFileSHA256(NSURL *url) {
    if (!url) return nil;
    struct stat st;
    if (lstat(url.fileSystemRepresentation,&st)!=0 || !S_ISREG(st.st_mode)) return nil;
    FILE *f=fopen(url.fileSystemRepresentation,"rb");
    if (!f) return nil;
    CC_SHA256_CTX c; CC_SHA256_Init(&c);
    unsigned char bytes[65536],md[CC_SHA256_DIGEST_LENGTH];size_t n;
    while ((n=fread(bytes,1,sizeof(bytes),f))) CC_SHA256_Update(&c,bytes,(CC_LONG)n);
    BOOL error=ferror(f)!=0;fclose(f);
    if (error) return nil;
    CC_SHA256_Final(md,&c);return Hex(md);
}
NSString *RKCacheKey(NSArray<NSString *> *parts) {
    // Length-framed UTF-8 fields eliminate argument-concatenation collisions.
    CC_SHA256_CTX c;CC_SHA256_Init(&c);
    for (NSString *part in parts) {
        NSData *bytes=[part dataUsingEncoding:NSUTF8StringEncoding];
        if (!bytes || bytes.length>UINT32_MAX) return nil;
        uint64_t n=bytes.length;
        unsigned char frame[8];for(unsigned i=0;i<8;i++)frame[i]=(unsigned char)(n>>(8*i));
        CC_SHA256_Update(&c,frame,sizeof(frame));
        CC_SHA256_Update(&c,bytes.bytes,(CC_LONG)bytes.length);
    }
    unsigned char md[CC_SHA256_DIGEST_LENGTH];CC_SHA256_Final(md,&c);return Hex(md);
}
// The cache is private to the serial builder. Reject a linked/non-directory
// cache root; never enumerate or delete its target.
static int CacheRootStatus(NSURL *cache){
    if(!cache.isFileURL)return -1;
    struct stat st;
    if(lstat(cache.path.fileSystemRepresentation,&st)!=0)return errno==ENOENT?0:-1;
    return S_ISDIR(st.st_mode)?1:-1;
}
static NSURL *Entry(NSURL *cache,NSString *key) {
    return cache.isFileURL&&Match(key,@"\\A[0-9a-f]{64}\\z",64)?[cache URLByAppendingPathComponent:key isDirectory:YES]:nil;
}
static BOOL Restore(NSURL *cache, NSString *key, NSURL *destination, NSDate **touched) {
    if(CacheRootStatus(cache)!=1||!destination.isFileURL)return NO;
    NSURL *entry=Entry(cache,key);
    if (!entry || !RKProjectChild(cache,key,YES)) return NO;
    NSURL *object=RKProjectChild(entry,@"object.o",NO),*checksum=RKProjectChild(entry,@"sha256",NO);
    if(!object||!checksum) return NO;
    NSNumber *size=nil;
    if(![checksum getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||size.unsignedLongLongValue!=64) return NO;
    NSString *expected=[NSString stringWithContentsOfURL:checksum encoding:NSUTF8StringEncoding error:NULL];
    NSString *actual=RKFileSHA256(object);
    if(!Match(expected,@"\\A[0-9a-f]{64}\\z",64)||![actual isEqualToString:expected])return NO;
    NSFileManager *fm=NSFileManager.defaultManager;
    // Stage in the private work directory and publish only verified bytes.
    // A copy failure cannot leave a partial object at the compiler's destination.
    NSURL *partial=[[destination URLByDeletingLastPathComponent] URLByAppendingPathComponent:
        [@".restore-" stringByAppendingString:NSUUID.UUID.UUIDString]];
    BOOL ok=[fm copyItemAtURL:object toURL:partial error:NULL]&&
        [RKFileSHA256(partial) isEqualToString:expected]&&[fm moveItemAtURL:partial toURL:destination error:NULL];
    if(!ok){[fm removeItemAtURL:partial error:NULL];return NO;}
    // Touch only after a fully verified restore. Directory timestamp is the LRU clock.
    NSDate *now=[NSDate date];
    if([fm setAttributes:@{NSFileModificationDate:now} ofItemAtPath:entry.path error:NULL]&&touched)*touched=now;
    return YES;
}
BOOL RKRestoreObject(NSURL *cache, NSString *key, NSURL *destination){
    return Restore(cache,key,destination,NULL);
}
NSURL *RKObjectCacheURL(void){
    NSURL *support=[NSFileManager.defaultManager URLsForDirectory:NSApplicationSupportDirectory inDomains:NSUserDomainMask].firstObject;
    return [support URLByAppendingPathComponent:@"RecompKit/ObjectCache-v1" isDirectory:YES];
}
static BOOL EnsureCacheRoot(NSURL *cache){
    int status=CacheRootStatus(cache);
    if(status<0)return NO;
    if(!status&&![NSFileManager.defaultManager createDirectoryAtURL:cache withIntermediateDirectories:YES attributes:nil error:NULL])return NO;
    return CacheRootStatus(cache)==1;
}
static NSArray<NSDictionary *> *CacheEntries(NSURL *cache,BOOL cleanPending,NSUInteger *removed){
    NSFileManager *fm=NSFileManager.defaultManager;
    if(removed)*removed=0;
    int status=CacheRootStatus(cache);
    if(status<0)return nil;
    if(!status)return @[];
    NSArray *children=[fm contentsOfDirectoryAtURL:cache includingPropertiesForKeys:nil options:0 error:NULL];
    if(!children)return nil;
    NSMutableArray *entries=[NSMutableArray array];
    for(NSURL *child in children){
        NSString *name=child.lastPathComponent;
        if(cleanPending&&[name hasPrefix:@".pending-"]&&[[NSUUID alloc] initWithUUIDString:[name substringFromIndex:9]]){
            // Distinguish an I/O failure from a confirmed link or non-directory.
            // A failed inspection must not report successful recovery.
            struct stat pendingStat;
            if(lstat(child.path.fileSystemRepresentation,&pendingStat)!=0)return nil;
            if(!S_ISDIR(pendingStat.st_mode))continue;
            if(![fm removeItemAtURL:child error:NULL])return nil;
            if(removed)(*removed)++;
            continue;
        }
        if(!Entry(cache,name))continue;
        struct stat entryStat,objectStat;
        if(lstat(child.path.fileSystemRepresentation,&entryStat)!=0)return nil;
        if(!S_ISDIR(entryStat.st_mode))continue;
        NSURL *object=[child URLByAppendingPathComponent:@"object.o"];
        unsigned long long bytes=0;
        if(lstat(object.path.fileSystemRepresentation,&objectStat)==0){
            if(S_ISREG(objectStat.st_mode))bytes=(unsigned long long)objectStat.st_size;
        }else if(errno!=ENOENT)return nil;
        // Reuse directory metadata instead of another Foundation attributes lookup.
        NSTimeInterval modified=(NSTimeInterval)entryStat.st_mtimespec.tv_sec+
            (NSTimeInterval)entryStat.st_mtimespec.tv_nsec/1000000000.0;
        [entries addObject:@{@"key":name,@"bytes":@(bytes),@"date":[NSDate dateWithTimeIntervalSince1970:modified]}];
    }
    return entries;
}
BOOL RKPrepareObjectCache(NSURL *cache,NSUInteger *removed){
    if(removed)*removed=0;
    return EnsureCacheRoot(cache)&&CacheEntries(cache,YES,removed)!=nil;
}
NSDictionary *RKObjectCacheStats(NSURL *cache){
    NSArray *entries=CacheEntries(cache,NO,NULL);
    if(!entries)return @{@"available":@NO};
    unsigned long long total=0;
    for(NSDictionary *entry in entries){
        unsigned long long n=[entry[@"bytes"] unsignedLongLongValue];
        if(n>ULLONG_MAX-total)return @{@"available":@NO};
        total+=n;
    }
    return @{@"available":@YES,@"entries":@(entries.count),@"bytes":@(total)};
}
BOOL RKClearObjectCache(NSURL *cache){
    NSArray *entries=CacheEntries(cache,YES,NULL);
    if(!entries)return NO;
    NSFileManager *fm=NSFileManager.defaultManager;
    BOOL ok=YES;
    for(NSDictionary *entry in entries)if(![fm removeItemAtURL:Entry(cache,entry[@"key"]) error:NULL])ok=NO;
    return ok;
}
@interface RKObjectCacheSession ()
@property(nonatomic,strong) NSURL *root;
@property(nonatomic,strong) NSMutableDictionary<NSString *,NSDictionary *> *index;
@property(nonatomic) unsigned long long used,budget;
@property(nonatomic) BOOL evict,valid;
@property(nonatomic) NSUInteger evictions;
@end

@implementation RKObjectCacheSession
+ (instancetype)openCache:(NSURL *)cache budget:(unsigned long long)budget evict:(BOOL)evict recoverPending:(BOOL)recover removed:(NSUInteger *)removed{
    if(removed)*removed=0;
    if(!EnsureCacheRoot(cache))return nil;
    NSArray *entries=CacheEntries(cache,recover,removed);
    if(!entries)return nil;
    RKObjectCacheSession *session=[self new];
    session.root=cache;session.budget=budget;session.evict=evict;
    session.index=[NSMutableDictionary dictionaryWithCapacity:entries.count];
    for(NSDictionary *item in entries){
        unsigned long long bytes=[item[@"bytes"] unsignedLongLongValue];
        if(bytes>ULLONG_MAX-session.used)return nil;
        session.used+=bytes;session.index[item[@"key"]]=item;
    }
    session.valid=YES;return session;
}
- (NSDictionary *)stats{
    return @{@"available":@(_valid),@"entries":@(_index.count),@"bytes":@(_used),
             @"directory_scans":@1,@"evictions":@(_evictions)};
}
- (BOOL)restoreKey:(NSString *)key to:(NSURL *)destination{
    if(!_valid||!Entry(_root,key)||!_index[key])return NO;
    NSDate *touched=nil;
    if(!Restore(_root,key,destination,&touched))return NO;
    if(touched){
        NSDictionary *old=_index[key];
        _index[key]=@{@"key":key,@"bytes":old[@"bytes"],@"date":touched};
    }
    return YES;
}
- (BOOL)removeKey:(NSString *)key{
    NSDictionary *old=_index[key];
    NSURL *entry=Entry(_root,key);
    if(!old||!entry||!RKProjectChild(_root,key,YES)||
       ![NSFileManager.defaultManager removeItemAtURL:entry error:NULL]){
        _valid=NO;return NO;
    }
    _used-=[old[@"bytes"] unsignedLongLongValue];
    [_index removeObjectForKey:key];
    return YES;
}
- (BOOL)storeKey:(NSString *)key object:(NSURL *)object{
    if(!_valid||CacheRootStatus(_root)!=1){_valid=NO;return NO;}
    NSURL *entry=Entry(_root,key);
    if(!entry||!object.isFileURL)return NO;
    NSFileManager *fm=NSFileManager.defaultManager;
    struct stat inputStat,existing;
    if(lstat(object.path.fileSystemRepresentation,&inputStat)||!S_ISREG(inputStat.st_mode)||inputStat.st_size<=0)return NO;
    unsigned long long incoming=(unsigned long long)inputStat.st_size;
    if(incoming>64ull*1024*1024||incoming>_budget)return NO;
    NSString *hash=RKFileSHA256(object);if(!hash)return NO;
    BOOL replacing=lstat(entry.path.fileSystemRepresentation,&existing)==0;
    if((replacing?!S_ISDIR(existing.st_mode):errno!=ENOENT)||replacing!=(_index[key]!=nil)){
        _valid=NO;return NO; // external mutation or inspection failure: fail closed
    }
    unsigned long long oldBytes=[_index[key][@"bytes"] unsignedLongLongValue];
    unsigned long long usedWithoutOld=_used-oldBytes;
    if(usedWithoutOld>_budget-incoming&&!_evict)return NO;
    // Stage and verify the replacement before deleting any committed objects.
    // The committed-object budget remains unchanged; one pending object (<=64 MiB)
    // can temporarily exceed it. Failed staging cannot evict useful entries.
    NSURL *tmp=[_root URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    if(![fm createDirectoryAtURL:tmp withIntermediateDirectories:NO attributes:nil error:NULL])return NO;
    NSURL *staged=[tmp URLByAppendingPathComponent:@"object.o"];
    BOOL ok=[fm copyItemAtURL:object toURL:staged error:NULL]&&[RKFileSHA256(staged) isEqualToString:hash]&&
        [hash writeToURL:[tmp URLByAppendingPathComponent:@"sha256"] atomically:YES encoding:NSUTF8StringEncoding error:NULL];
    struct stat stagedStat;
    if(ok)ok=lstat(staged.path.fileSystemRepresentation,&stagedStat)==0&&S_ISREG(stagedStat.st_mode)&&
        (unsigned long long)stagedStat.st_size==incoming;
    if(ok&&usedWithoutOld>_budget-incoming){
        NSArray *candidates=[_index.allValues sortedArrayUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"date" ascending:YES],
            [NSSortDescriptor sortDescriptorWithKey:@"key" ascending:YES]]];
        for(NSDictionary *item in candidates){
            if(usedWithoutOld<=_budget-incoming)break;
            NSString *candidate=item[@"key"];
            if([candidate isEqual:key])continue;
            if(![self removeKey:candidate]){ok=NO;break;}
            _evictions++;usedWithoutOld=_used-oldBytes;
        }
    }
    if(usedWithoutOld>_budget-incoming)ok=NO;
    if(ok&&replacing)ok=[self removeKey:key];
    if(ok)ok=[fm moveItemAtURL:tmp toURL:entry error:NULL];
    if(!ok){
        if(![fm removeItemAtURL:tmp error:NULL])_valid=NO;
        return NO;
    }
    _index[key]=@{@"key":key,@"bytes":@(incoming),@"date":[NSDate date]};
    _used+=incoming;
    return YES;
}
@end

static BOOL Store(NSURL *cache,NSString *key,NSURL *object,unsigned long long budget,BOOL evict){
    if(!Entry(cache,key))return NO;
    return [[RKObjectCacheSession openCache:cache budget:budget evict:evict recoverPending:NO removed:NULL] storeKey:key object:object];
}
BOOL RKStoreObject(NSURL *cache,NSString *key,NSURL *object){
    return Store(cache,key,object,512ull*1024*1024,YES);
}
BOOL RKStoreObjectWithBudget(NSURL *cache,NSString *key,NSURL *object,unsigned long long budget){
    return Store(cache,key,object,budget,NO);
}
BOOL RKStoreObjectEvictingWithBudget(NSURL *cache,NSString *key,NSURL *object,unsigned long long budget){
    return Store(cache,key,object,budget,YES);
}
BOOL RKInstallBundledProject(NSURL *projects,NSURL *fixtures,NSString *folder,NSString **diagnostic){
    NSFileManager *fm=NSFileManager.defaultManager;
    if(diagnostic)*diagnostic=nil;
    if(!projects||!fixtures||!Match(folder,@"\\A[A-Za-z][A-Za-z0-9_-]*\\z",64)||
        ![fm createDirectoryAtURL:projects withIntermediateDirectories:YES attributes:nil error:NULL]){
        if(diagnostic)*diagnostic=@"Cannot create Projects folder.";return NO;
    }
    struct stat st;
    if(lstat(projects.path.fileSystemRepresentation,&st)!=0||!S_ISDIR(st.st_mode)){
        if(diagnostic)*diagnostic=@"Projects must be a real directory, not a link.";return NO;
    }
    NSURL *example=[projects URLByAppendingPathComponent:folder isDirectory:YES];
    if([fm fileExistsAtPath:example.path])return YES;
    NSURL *staging=[projects URLByAppendingPathComponent:[@".example-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    BOOL ok=[fm copyItemAtURL:fixtures toURL:staging error:NULL];
    if(ok)ok=[fm moveItemAtURL:staging toURL:example error:NULL];
    if(!ok){[fm removeItemAtURL:staging error:NULL];if(diagnostic)*diagnostic=[NSString stringWithFormat:@"Cannot create %@ project.",folder];}
    return ok;
}
BOOL RKInstallExample(NSURL *projects,NSURL *fixtures,NSString **diagnostic){
    return RKInstallBundledProject(projects,fixtures,@"Example",diagnostic);
}
