#import "rk_project.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static void check(BOOL condition,const char *label){
    if(!condition){fprintf(stderr,"FAIL: %s\n",label);exit(1);}
}
static void writeText(NSURL *url,NSString *text){
    check([text writeToURL:url atomically:YES encoding:NSUTF8StringEncoding error:NULL],"write file");
}
static void writeManifest(NSURL *root,NSDictionary *value){
    NSData *data=[NSJSONSerialization dataWithJSONObject:value options:0 error:NULL];
    check(data&&[data writeToURL:[root URLByAppendingPathComponent:@"recompkit.json"] options:NSDataWritingAtomic error:NULL],"write manifest");
}
static NSURL *buildFixture(NSURL *builds,NSString *name,NSString *status,NSTimeInterval time){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *run=[builds URLByAppendingPathComponent:name isDirectory:YES];
    check([fm createDirectoryAtURL:run withIntermediateDirectories:YES attributes:nil error:NULL],"create build fixture");
    NSURL *report=[run URLByAppendingPathComponent:@"report.json"];
    if(status){
        NSData *data=[NSJSONSerialization dataWithJSONObject:@{@"schema":@1,@"steps":@[],@"summary":@"fixture",@"status":status} options:0 error:NULL];
        check([data writeToURL:report options:NSDataWritingAtomic error:NULL],"write build report");
        check([fm setAttributes:@{NSFileModificationDate:[NSDate dateWithTimeIntervalSince1970:time]} ofItemAtPath:report.path error:NULL],"set report date");
    }
    return run;
}
static void testBuildRetentionEdges(NSURL *temp){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *builds=[temp URLByAppendingPathComponent:@"BuildsEdges" isDirectory:YES];
    // Equal timestamps: deterministic order (name ascending) decides which runs are kept.
    NSMutableArray *names=[NSMutableArray array];
    for(NSUInteger i=0;i<40;i++){
        NSString *name=[NSString stringWithFormat:@"00000000-0000-0000-0000-%012lu",(unsigned long)i];
        [names addObject:name];buildFixture(builds,name,@"failed",500);
    }
    NSArray *old=RKOldBuildFolders(builds,3,nil);
    check(old.count==37&&[old.firstObject isEqual:names[3]]&&[old.lastObject isEqual:names[39]],"deterministic order for equal dates");
    // Lowercase UUID spelling is accepted; an oversized report is never eligible.
    NSString *lower=[NSUUID.UUID.UUIDString lowercaseString];
    buildFixture(builds,lower,@"failed",1);
    check([RKOldBuildFolders(builds,0,nil) containsObject:lower],"lowercase UUID eligible");
    NSString *big=NSUUID.UUID.UUIDString;
    NSURL *bigRun=buildFixture(builds,big,@"failed",1);
    NSURL *bigReport=[bigRun URLByAppendingPathComponent:@"report.json"];
    NSFileHandle *handle=[NSFileHandle fileHandleForWritingToURL:bigReport error:NULL];
    check(handle!=nil,"open oversized report");
    check([handle truncateAtOffset:16ull*1024*1024+1 error:NULL],"truncate oversized report");
    check([handle closeAndReturnError:NULL],"close oversized report");
    NSNumber *bigSize=nil;
    check([bigReport getResourceValue:&bigSize forKey:NSURLFileSizeKey error:NULL]&&bigSize.unsignedLongLongValue==16ull*1024*1024+1,"oversized report size");
    check(![RKOldBuildFolders(builds,0,nil) containsObject:big]&&!RKDeleteFinishedBuildFolder(builds,big),"oversized report retained");
    // Wrong schema type, boolean schema and non-terminal status are not terminal reports.
    NSArray *bad=@[@{@"schema":@YES,@"steps":@[],@"summary":@"x",@"status":@"failed"},@{@"schema":@2,@"steps":@[],@"summary":@"x",@"status":@"failed"},
                   @{@"schema":@1,@"steps":@{},@"summary":@"x",@"status":@"failed"},@{@"schema":@1,@"steps":@[],@"summary":@1,@"status":@"failed"}];
    for(NSDictionary *record in bad){
        NSString *name=NSUUID.UUID.UUIDString;NSURL *run=buildFixture(builds,name,nil,0);
        check([[NSJSONSerialization dataWithJSONObject:record options:0 error:NULL] writeToURL:[run URLByAppendingPathComponent:@"report.json"] atomically:YES],"write malformed report");
        check(![RKOldBuildFolders(builds,0,nil) containsObject:name],"malformed terminal report retained");
    }
    (void)fm;
}
static NSData *dylibFixture(NSString *install,NSString *dependency,uint32_t platform){
    // Minimal thin arm64 MH_DYLIB: LC_BUILD_VERSION + LC_ID_DYLIB + one LC_LOAD_DYLIB.
    NSMutableData *cmds=[NSMutableData data];
    uint32_t build[6]={0x32,24,platform,0x100000,0x120000,0};[cmds appendBytes:build length:sizeof build];
    for(NSUInteger i=0;i<2;i++){
        NSString *name=i?dependency:install;
        NSMutableData *raw=[[name dataUsingEncoding:NSUTF8StringEncoding] mutableCopy];
        [raw appendBytes:"\0" length:1];while((24+raw.length)%8)[raw appendBytes:"\0" length:1];
        uint32_t head[6]={i?0xc:0xd,(uint32_t)(24+raw.length),24,0,0x10000,0x10000};
        [cmds appendBytes:head length:sizeof head];[cmds appendData:raw];
    }
    uint32_t mach[8]={0xfeedfacf,0x0100000c,0,6,3,(uint32_t)cmds.length,0,0};
    NSMutableData *file=[NSMutableData dataWithBytes:mach length:sizeof mach];
    [file appendData:cmds];[file increaseLengthBy:64];
    return file;
}
static void writeFramework(NSURL *root,NSString *relative,NSString *stem,NSData *binary,NSString *execName){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *dir=[root URLByAppendingPathComponent:relative isDirectory:YES];
    check([fm createDirectoryAtURL:dir withIntermediateDirectories:YES attributes:nil error:NULL],"create framework");
    check([binary writeToURL:[dir URLByAppendingPathComponent:stem] atomically:YES],"write framework binary");
    NSData *plist=[NSPropertyListSerialization dataWithPropertyList:@{@"CFBundleExecutable":execName,@"CFBundlePackageType":@"FMWK"} format:NSPropertyListXMLFormat_v1_0 options:0 error:NULL];
    check([plist writeToURL:[dir URLByAppendingPathComponent:@"Info.plist"] atomically:YES],"write framework plist");
}
static void testEmbeddedFrameworks(NSURL *root){
    NSFileManager *fm=NSFileManager.defaultManager;NSString *why=nil;
    writeText([root URLByAppendingPathComponent:@"a.c"],@"int x=1;");
    NSMutableDictionary *d=[@{@"schema":@2,@"name":@"Example",@"bundle_id":@"dev.example.app",@"sources":@[@"a.c"],@"embedded_frameworks":@[@"Vendor/Foo.framework"]} mutableCopy];
    NSString *sys=@"/usr/lib/libSystem.B.dylib";
    writeFramework(root,@"Vendor/Foo.framework",@"Foo",dylibFixture(@"@rpath/Foo.framework/Foo",sys,2),@"Foo");
    writeManifest(root,d);
    NSDictionary *ok=RKLoadProjectManifest(root,&why);
    check(ok&&[ok[@"embedded_frameworks"] count]==1,"valid embedded framework");
    NSDictionary *details=nil;
    check(!RKValidateEmbeddedFrameworks(root,@[@"Vendor/Foo.framework"],&details)&&[details[@"Foo"][@"install_name"] isEqual:@"@rpath/Foo.framework/Foo"],"framework details");
    // Distinct source directories map to the same case-insensitive bundle name.
    writeFramework(root,@"Other/foo.framework",@"foo",dylibFixture(@"@rpath/foo.framework/foo",sys,2),@"foo");
    check(RKValidateEmbeddedFrameworks(root,@[@"Vendor/Foo.framework",@"Other/foo.framework"],NULL)!=nil,"reject case-folded framework destination collision");
    [fm removeItemAtURL:[root URLByAppendingPathComponent:@"Other"] error:NULL];
    NSURL *link=[root URLByAppendingPathComponent:@"Vendor/Foo.framework/Linked"];
    check([fm createSymbolicLinkAtURL:link withDestinationURL:[root URLByAppendingPathComponent:@"a.c"] error:NULL],"create linked framework resource");
    check(!RKLoadProjectManifest(root,&why),"reject linked nested framework resource at load time");
    [fm removeItemAtURL:link error:NULL];
    d[@"schema"]=@1;writeManifest(root,d);check(!RKLoadProjectManifest(root,&why),"schema 1 rejects frameworks");d[@"schema"]=@2;
    NSArray *cases=@[
        @[@"@rpath/Other.framework/Other",@"/usr/lib/libSystem.B.dylib",@2,@"Foo",@"wrong install name"],
        @[@"@rpath/Foo.framework/Foo",@"/usr/lib/libSystem.B.dylib",@7,@"Foo",@"wrong platform"],
        @[@"@rpath/Foo.framework/Foo",@"@rpath/Missing.framework/Missing",@2,@"Foo",@"missing dependency framework"],
        @[@"@rpath/Foo.framework/Foo",@"/opt/local/lib/libx.dylib",@2,@"Foo",@"absolute non-system dependency"],
        @[@"@rpath/Foo.framework/Foo",@"/usr/lib/libSystem.B.dylib",@2,@"Wrong",@"plist executable mismatch"]];
    for(NSArray *item in cases){
        [fm removeItemAtURL:[root URLByAppendingPathComponent:@"Vendor"] error:NULL];
        writeFramework(root,@"Vendor/Foo.framework",@"Foo",dylibFixture(item[0],item[1],[item[2] unsignedIntValue]),item[3]);
        writeManifest(root,d);check(!RKLoadProjectManifest(root,&why)&&why.length,[item[4] UTF8String]);
    }
    for(id bad in @[@[@"Vendor/Foo.fw"],@[@"Vendor/Foo.framework",@"Other/Foo.framework"],@[@"../Foo.framework"],@"Vendor/Foo.framework"]){
        d[@"embedded_frameworks"]=bad;writeManifest(root,d);check(!RKLoadProjectManifest(root,&why),"reject invalid framework list");
    }
    [fm removeItemAtURL:[root URLByAppendingPathComponent:@"Vendor"] error:NULL];
    NSMutableDictionary *share=[@{@"schema":@2,@"name":@"Share",@"bundle_id":@"dev.example.share",@"sources":@[@"a.c"],@"file_sharing":@YES} mutableCopy];
    writeManifest(root,share);
    NSDictionary *shared=RKLoadProjectManifest(root,&why);
    check(shared&&[shared[@"file_sharing"] boolValue],"file_sharing accepted in schema 2");
    share[@"file_sharing"]=@1;writeManifest(root,share);check(!RKLoadProjectManifest(root,&why),"file_sharing rejects non-boolean");
    share[@"file_sharing"]=@YES;share[@"schema"]=@1;writeManifest(root,share);check(!RKLoadProjectManifest(root,&why),"file_sharing rejects schema 1");
}
static void testBuildRetention(NSURL *temp){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *builds=[temp URLByAppendingPathComponent:@"Builds" isDirectory:YES];
    NSMutableArray<NSString *> *names=[NSMutableArray array];
    NSArray *statuses=@[@"passed_project_build",@"failed",@"stopped",@"passed_build_suite",@"passed_project_build",@"running"];
    for(NSUInteger i=0;i<statuses.count;i++){
        NSString *name=[NSString stringWithFormat:@"00000000-0000-0000-0000-%012lu",(unsigned long)i];
        [names addObject:name];
        buildFixture(builds,name,statuses[i],100+i);
    }
    NSString *missing=NSUUID.UUID.UUIDString,*malformed=NSUUID.UUID.UUIDString,*linked=NSUUID.UUID.UUIDString,*reportLinked=NSUUID.UUID.UUIDString;
    buildFixture(builds,missing,nil,0);
    NSURL *bad=buildFixture(builds,malformed,nil,0);
    writeText([bad URLByAppendingPathComponent:@"report.json"],@"{");
    NSURL *manual=buildFixture(builds,@"manual-not-a-uuid",@"passed_project_build",1);
    NSURL *outside=buildFixture(temp,NSUUID.UUID.UUIDString,@"passed_project_build",1);
    check([fm createSymbolicLinkAtURL:[builds URLByAppendingPathComponent:linked] withDestinationURL:outside error:NULL],"link run");
    NSURL *linkedReportRun=buildFixture(builds,reportLinked,nil,0);
    check([fm createSymbolicLinkAtURL:[linkedReportRun URLByAppendingPathComponent:@"report.json"] withDestinationURL:[outside URLByAppendingPathComponent:@"report.json"] error:NULL],"link report");
    check([RKOldBuildFolders(builds,3,nil) isEqual:@[names[1],names[0]]],"retain latest three finished runs");
    check([RKOldBuildFolders(builds,3,names[0]) isEqual:@[names[1]]],"retain protected older run");
    check([RKOldBuildFolders(builds,99,nil) count]==0,"no excess builds");
    for(NSString *name in @[names[5],missing,malformed,linked,reportLinked,manual.lastPathComponent,@"../outside"]){
        check(!RKDeleteFinishedBuildFolder(builds,name),"refuse non-finished or unrelated folder");
    }
    NSURL *rootLink=[temp URLByAppendingPathComponent:@"linked-builds"];
    check([fm createSymbolicLinkAtURL:rootLink withDestinationURL:builds error:NULL],"link builds root");
    check([RKOldBuildFolders(rootLink,0,nil) count]==0&&!RKDeleteFinishedBuildFolder(rootLink,names[0]),"reject linked root");
    check(RKDeleteFinishedBuildFolder(builds,names[1]),"delete selected terminal run");
    check(![fm fileExistsAtPath:[builds URLByAppendingPathComponent:names[1]].path],"terminal folder removed");
    for(NSString *name in @[names[0],names[2],names[3],names[4],names[5],missing,malformed,linked,reportLinked,manual.lastPathComponent]){
        check([fm fileExistsAtPath:[builds URLByAppendingPathComponent:name].path],"retained folder survives");
    }
    check([fm fileExistsAtPath:outside.path],"external target survives");
}
int main(int argc,char **argv){
    if(argc==3&&!strcmp(argv[1],"--validate-manifest")){
        @autoreleasepool {
            NSString *path=[NSString stringWithUTF8String:argv[2]],*why=nil;
            NSDictionary *manifest=path?RKLoadProjectManifest([NSURL fileURLWithPath:path isDirectory:YES],&why):nil;
            if(!manifest){fprintf(stderr,"Exported manifest rejected: %s\n",(why?:@"invalid path").UTF8String);return 1;}
            printf("Exported manifest accepted: %lu static libraries\n",(unsigned long)[manifest[@"static_libraries"] count]);
            return 0;
        }
    }
    if(argc!=1)return 64;
    @autoreleasepool {
        NSFileManager *fm=NSFileManager.defaultManager;
        NSURL *temp=[fm.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
        NSURL *root=[temp URLByAppendingPathComponent:@"project" isDirectory:YES];
        NSURL *cache=[temp URLByAppendingPathComponent:@"cache" isDirectory:YES];
        check([fm createDirectoryAtURL:root withIntermediateDirectories:YES attributes:nil error:NULL],"create project");
        @try {
            testBuildRetention(temp);
            testBuildRetentionEdges(temp);
            testEmbeddedFrameworks(root);
            NSURL *source=[root URLByAppendingPathComponent:@"a.c"];
            writeText(source,@"int x=1;");
            NSMutableDictionary *d=[@{@"schema":@1,@"name":@"Example",@"bundle_id":@"dev.example.app",@"sources":@[@"a.c"]} mutableCopy];
            NSString *why=nil;
            check(!RKLoadProjectManifest(root,&why)&&why.length,"missing manifest");
            writeManifest(root,d);
            NSDictionary *valid=RKLoadProjectManifest(root,&why);
            check(valid&&!why,"valid project");
            check([valid[@"optimization"] isEqual:@"1"],"optimization default");
            check([RKPreprocessedLanguage(RKSourceLanguage(@"main.mm")) isEqual:@"objective-c++-cpp-output"],"ObjC++ language");
            // Manifest v2: per-target settings; v1 stays strict.
            NSURL *incDir=[root URLByAppendingPathComponent:@"extra" isDirectory:YES];
            check([fm createDirectoryAtURL:incDir withIntermediateDirectories:YES attributes:nil error:NULL],"create extra include");
            writeText([root URLByAppendingPathComponent:@"t.c"],@"int t=1;");
            NSMutableDictionary *v2=[d mutableCopy];v2[@"schema"]=@2;
            NSDictionary *target=@{@"name":@"Core",@"sources":@[@"t.c"],@"optimization":@"s",@"include_dirs":@[@"extra"],@"defines":@{@"MODE":@"2"}};
            v2[@"library_targets"]=@[target];writeManifest(root,v2);
            NSDictionary *loaded=RKLoadProjectManifest(root,&why);
            check(loaded&&[loaded[@"schema"] isEqual:@2]&&[loaded[@"library_targets"][0][@"optimization"] isEqual:@"s"],"schema 2 target settings");
            d[@"library_targets"]=@[target];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"schema 1 rejects target settings");
            NSDictionary *plain=@{@"name":@"Core",@"sources":@[@"t.c"]};
            d[@"library_targets"]=@[plain];writeManifest(root,d);
            check(RKLoadProjectManifest(root,&why),"schema 1 plain target still valid");
            NSArray *badTargets=@[@{@"name":@"Core",@"sources":@[@"t.c"],@"optimization":@3},@{@"name":@"Core",@"sources":@[@"t.c"],@"include_dirs":@[@"../x"]},
                @{@"name":@"Core",@"sources":@[@"t.c"],@"defines":@{@"bad-key":@"x"}},@{@"name":@"Core",@"sources":@[@"t.c"],@"flags":@[@"-x"]}];
            for(NSDictionary *bad in badTargets){v2[@"library_targets"]=@[bad];writeManifest(root,v2);check(!RKLoadProjectManifest(root,&why),"reject invalid schema 2 target");}
            [d removeObjectForKey:@"library_targets"];
            [fm removeItemAtURL:[root URLByAppendingPathComponent:@"t.c"] error:NULL];
            // Build 11: structured compiler and link settings.
            writeText([root URLByAppendingPathComponent:@"config.h"],@"#define VALUE 7");
            NSMutableDictionary *settings=[d mutableCopy];settings[@"schema"]=@2;
            settings[@"forced_includes"]=@[@"config.h"];
            settings[@"fp_contract"]=@"off";settings[@"system_libraries"]=@[@"z",@"sqlite3"];
            writeManifest(root,settings);
            NSDictionary *newSettings=RKLoadProjectManifest(root,&why);
            check(newSettings&&[newSettings[@"fp_contract"] isEqual:@"off"]&&[newSettings[@"system_libraries"] count]==2,"Build 11 structured settings");
            settings[@"schema"]=@1;writeManifest(root,settings);
            check(!RKLoadProjectManifest(root,&why),"schema 1 rejects Build 11 keys");
            settings[@"schema"]=@2;
            for(id bad in @[@[@"missing.h"],@[@"../config.h"],@[@1],@"config.h"]){
                settings[@"forced_includes"]=bad;writeManifest(root,settings);
                check(!RKLoadProjectManifest(root,&why),"reject invalid forced includes");
            }
            settings[@"forced_includes"]=@[@"config.h"];
            for(id bad in @[@"unsafe",@1,@YES]){
                settings[@"fp_contract"]=bad;writeManifest(root,settings);
                check(!RKLoadProjectManifest(root,&why),"reject invalid fp_contract");
            }
            settings[@"fp_contract"]=@"off";
            for(id bad in @[@[@"z",@"z"],@[@"../z"],@[@"-lSystem"],@[@1]]){
                settings[@"system_libraries"]=bad;writeManifest(root,settings);
                check(!RKLoadProjectManifest(root,&why),"reject invalid system libraries");
            }
            settings[@"system_libraries"]=@[@"z"];
            settings[@"system_include_dirs"]=@[@"extra"];
            settings[@"language_standards"]=@{@"c":@"gnu11",@"c++":@"c++17"};
            settings[@"visibility"]=@"hidden";writeManifest(root,settings);
            check(RKLoadProjectManifest(root,&why),"Build 11 language and visibility settings");
            for(id bad in @[@{@"c":@"c++17"},@{@"unknown":@"c17"},@{@"c":@1},@[]]){
                settings[@"language_standards"]=bad;writeManifest(root,settings);
                check(!RKLoadProjectManifest(root,&why),"reject invalid language standards");
            }
            settings[@"language_standards"]=@{@"c":@"gnu11"};
            settings[@"visibility"]=@"protected";writeManifest(root,settings);
            check(!RKLoadProjectManifest(root,&why),"reject invalid visibility");
            settings[@"visibility"]=@"hidden";
            settings[@"system_include_dirs"]=@[@"missing"];writeManifest(root,settings);
            check(!RKLoadProjectManifest(root,&why),"reject missing system include directory");
            settings[@"system_include_dirs"]=@[@"extra"];
            [settings removeObjectForKey:@"system_libraries"];
            writeText([root URLByAppendingPathComponent:@"t.c"],@"int t=1;");
            NSDictionary *newTarget=@{@"name":@"Core",@"sources":@[@"t.c"],@"forced_includes":@[@"config.h"],@"fp_contract":@"default",@"language_standards":@{@"c":@"default"},@"visibility":@"default"};
            settings[@"library_targets"]=@[newTarget];writeManifest(root,settings);
            check(RKLoadProjectManifest(root,&why),"Build 11 target settings accepted");
            NSMutableDictionary *badTarget=[newTarget mutableCopy];badTarget[@"forced_includes"]=@[@"missing.h"];
            settings[@"library_targets"]=@[badTarget];writeManifest(root,settings);
            check(!RKLoadProjectManifest(root,&why),"reject missing target forced include");
            [fm removeItemAtURL:[root URLByAppendingPathComponent:@"t.c"] error:NULL];
            [fm removeItemAtURL:[root URLByAppendingPathComponent:@"config.h"] error:NULL];
            // Resources: schema 2 app manifests only; safe relative files/directories.
            NSURL *resDir=[root URLByAppendingPathComponent:@"Assets" isDirectory:YES];
            check([fm createDirectoryAtURL:resDir withIntermediateDirectories:YES attributes:nil error:NULL],"create resources");
            writeText([resDir URLByAppendingPathComponent:@"a.txt"],@"x");
            NSMutableDictionary *res=[d mutableCopy];res[@"schema"]=@2;res[@"resources"]=@[@"Assets",@"a.c"];writeManifest(root,res);
            check([RKLoadProjectManifest(root,&why)[@"resources"] count]==2,"schema 2 resources");
            res[@"schema"]=@1;writeManifest(root,res);check(!RKLoadProjectManifest(root,&why),"schema 1 rejects resources");
            res[@"schema"]=@2;
            for(id bad in @[@[@"../a.c"],@[@"Assets",@"assets"],@[@"missing"],@[@3],@"Assets"]){res[@"resources"]=bad;writeManifest(root,res);check(!RKLoadProjectManifest(root,&why),"reject invalid resources");}
            [fm removeItemAtURL:resDir error:NULL];
            d[@"sources"]=@[@"../a.c"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject traversal");
            d[@"sources"]=@[@"a.c",@"a.c"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject duplicate");
            d[@"sources"]=@[@"a.c"];d[@"schema"]=@YES;writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject boolean schema");
            d[@"schema"]=@1;d[@"flags"]=@[@"-fplugin=evil"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject raw flags");
            [d removeObjectForKey:@"flags"];d[@"bundle_id"]=@"dev.recompkit.builder";writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject reserved bundle");
            d[@"bundle_id"]=@"dev.example.app";
            d[@"defines"]=@{@"bad-key":@"x"};writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject bad macro");
            [d removeObjectForKey:@"defines"];
            NSURL *outside=[temp URLByAppendingPathComponent:@"outside.c"];writeText(outside,@"int y=1;");
            NSURL *link=[root URLByAppendingPathComponent:@"link.c"];
            check([fm createSymbolicLinkAtURL:link withDestinationURL:outside error:NULL],"create link");
            d[@"sources"]=@[@"link.c"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject source symlink");
            NSURL *dirLink=[root URLByAppendingPathComponent:@"dirlink"];
            check([fm createSymbolicLinkAtURL:dirLink withDestinationURL:temp error:NULL],"create directory link");
            d[@"sources"]=@[@"a.c"];d[@"include_dirs"]=@[@"dirlink"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject directory symlink");
            [d removeObjectForKey:@"include_dirs"];writeManifest(root,d);
            check(RKLoadProjectManifest(root,&why)!=nil,"valid again");
            d[@"static_libraries"]=@[@"missing.a"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject missing archive");
            writeText([root URLByAppendingPathComponent:@"libtest.a"],@"test path (archive checked at build time)");
            d[@"static_libraries"]=@[@"libtest.a"];writeManifest(root,d);
            check([RKLoadProjectManifest(root,&why)[@"static_libraries"] count]==1,"accept existing archive path");
            // Match the actual LLVM bootstrap inventory and test both schema boundaries.
            NSMutableArray *largeLibraries=[NSMutableArray array];
            for(NSUInteger i=0;i<257;i++){
                NSString *file=[NSString stringWithFormat:@"llvm%03lu.a",(unsigned long)i];
                writeText([root URLByAppendingPathComponent:file],@"loader path fixture");
                [largeLibraries addObject:file];
            }
            d[@"static_libraries"]=[largeLibraries subarrayWithRange:NSMakeRange(0,128)];writeManifest(root,d);
            check(RKLoadProjectManifest(root,&why)!=nil,"schema 1 accepts 128 libraries");
            d[@"static_libraries"]=[largeLibraries subarrayWithRange:NSMakeRange(0,129)];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"schema 1 rejects 129 libraries");
            d[@"schema"]=@2;
            for(NSNumber *count in @[@129,@162,@256]){
                d[@"static_libraries"]=[largeLibraries subarrayWithRange:NSMakeRange(0,count.unsignedIntegerValue)];writeManifest(root,d);
                check([RKLoadProjectManifest(root,&why)[@"static_libraries"] count]==count.unsignedIntegerValue,"schema 2 large library set accepted");
            }
            d[@"static_libraries"]=largeLibraries;writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"schema 2 rejects 257 libraries");
            d[@"schema"]=@1;
            [d removeObjectForKey:@"static_libraries"];
            d[@"product_type"]=@"static_library";writeManifest(root,d);
            valid=RKLoadProjectManifest(root,&why);
            check([valid[@"product_type"] isEqual:@"static_library"]&&[valid[@"frameworks"] count]==0,"standalone archive defaults");
            d[@"frameworks"]=@[@"UIKit"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject link frameworks on archive");
            [d removeObjectForKey:@"frameworks"];
            d[@"static_libraries"]=@[@"libtest.a"];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject link inputs on standalone archive");
            [d removeObjectForKey:@"static_libraries"];d[@"product_type"]=@"app";
            writeText([root URLByAppendingPathComponent:@"b.c"],@"int b=2;");
            d[@"library_targets"]=@[@{@"name":@"LibB",@"sources":@[@"b.c"]}];writeManifest(root,d);
            check([RKLoadProjectManifest(root,&why)[@"library_targets"] count]==1,"accept source library target");
            d[@"library_targets"]=@[@{@"name":@"LibB",@"sources":@[@"a.c"]}];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject duplicate app and library source");
            d[@"library_targets"]=@[@{@"name":@"LibB",@"sources":@[@"link.c"]}];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject linked library source");
            d[@"library_targets"]=@[@{@"name":@"LibB",@"sources":@[@"b.c"],@"flags":@[]}];writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject extra library target key");
            d[@"library_targets"]=@[@{@"name":@"LibB",@"sources":@[@"b.c"]}];d[@"product_type"]=@"static_library";writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"reject nested targets on standalone archive");
            [d removeObjectForKey:@"library_targets"];[d removeObjectForKey:@"product_type"];
            writeManifest(root,d);check(RKLoadProjectManifest(root,&why)!=nil,"legacy manifest remains valid");
            NSMutableArray *many=[NSMutableArray arrayWithObject:@"a.c"];
            for(NSUInteger i=0;i<1023;i++){
                NSString *file=[NSString stringWithFormat:@"stress%lu.c",(unsigned long)i];
                writeText([root URLByAppendingPathComponent:file],@"int x;");
                [many addObject:file];
            }
            d[@"sources"]=many;writeManifest(root,d);
            check(RKLoadProjectManifest(root,&why)!=nil,"1024-source app accepted");
            d[@"product_type"]=@"static_library";writeManifest(root,d);
            check(!RKLoadProjectManifest(root,&why),"standalone archive still capped at 512");
            [d removeObjectForKey:@"product_type"];d[@"sources"]=@[@"a.c"];
            d[@"library_targets"]=@[@{@"name":@"TooMany",@"sources":[many subarrayWithRange:NSMakeRange(1,513)]}];
            writeManifest(root,d);check(!RKLoadProjectManifest(root,&why),"source library member cap");
            [d removeObjectForKey:@"library_targets"];writeManifest(root,d);
            NSString *k=RKCacheKey(@[@"abc",@"def"]);
            check(k.length==64&&![k isEqual:RKCacheKey(@[@"ab",@"cdef"])],"framed cache key");
            check(![k isEqual:RKCacheKey(@[@"abc",@"changed"])],"changed input changes key");
            NSURL *obj=[temp URLByAppendingPathComponent:@"a.o"],*dest=[temp URLByAppendingPathComponent:@"restored.o"];
            writeText(obj,@"object bytes");
            check(!RKRestoreObject(cache,k,dest),"empty cache misses");
            check(RKStoreObject(cache,k,obj),"store cache entry");
            check(RKRestoreObject(cache,k,dest),"restore cache entry");
            check([RKFileSHA256(dest) isEqual:RKFileSHA256(obj)],"restored content");
            check([fm removeItemAtURL:dest error:NULL],"remove destination");
            NSURL *entry=[cache URLByAppendingPathComponent:k];
            writeText([entry URLByAppendingPathComponent:@"object.o"],@"corrupted bytes");
            check(!RKRestoreObject(cache,k,dest),"corruption misses");
            check(RKStoreObject(cache,k,obj),"repair corrupted cache");
            check(RKRestoreObject(cache,k,dest),"restore repaired object");
            check(!RKStoreObject(cache,@"../unsafe",obj),"reject unsafe cache key");
            // Simulate process death before the staging directory was renamed.
            NSURL *pending=[cache URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
            check([fm createDirectoryAtURL:pending withIntermediateDirectories:NO attributes:nil error:NULL],"create interrupted staging");
            writeText([pending URLByAppendingPathComponent:@"object.o"],@"incomplete");
            NSURL *unrelated=[cache URLByAppendingPathComponent:@".pending-not-a-uuid"];
            writeText(unrelated,@"preserve");
            NSURL *pendingFile=[cache URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString]];
            writeText(pendingFile,@"not a staging directory");
            NSURL *pendingLink=[cache URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString]];
            check([fm createSymbolicLinkAtURL:pendingLink withDestinationURL:root error:NULL],"create staging symlink");
            NSUInteger removed=0;
            check(RKPrepareObjectCache(cache,&removed)&&removed==1,"startup removes interrupted staging without a miss");
            check(![fm fileExistsAtPath:pending.path]&&[fm fileExistsAtPath:unrelated.path]&&[fm fileExistsAtPath:pendingFile.path]&&
                  [fm fileExistsAtPath:pendingLink.path]&&[fm fileExistsAtPath:source.path],"recovery is scoped");
            check(RKPrepareObjectCache(cache,&removed)&&removed==0,"recovery idempotent");
            // A store must not scavenge another staging directory. Preparation does.
            check([fm createDirectoryAtURL:pending withIntermediateDirectories:NO attributes:nil error:NULL],"create pending before store");
            check(RKStoreObject(cache,k,obj)&&[fm fileExistsAtPath:pending.path],"store leaves staging alone");
            check(RKPrepareObjectCache(cache,&removed)&&removed==1,"prepare owns staging cleanup");
            // Reading directory names can succeed even when child lstat is denied.
            if(geteuid()!=0){
                NSURL *locked=[temp URLByAppendingPathComponent:@"locked-cache" isDirectory:YES];
                check(RKPrepareObjectCache(locked,NULL),"create permission test cache");
                NSURL *lockedPending=[locked URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
                check([fm createDirectoryAtURL:lockedPending withIntermediateDirectories:NO attributes:nil error:NULL],"create locked staging");
                check(chmod(locked.path.fileSystemRepresentation,0600)==0,"remove search permission");
                BOOL prepared=RKPrepareObjectCache(locked,NULL);
                check(chmod(locked.path.fileSystemRepresentation,0700)==0,"restore search permission");
                check(!prepared&&[fm fileExistsAtPath:lockedPending.path],"permission failure is not successful recovery");
                check(RKPrepareObjectCache(locked,&removed)&&removed==1,"retry permission recovery");
            }

            NSURL *retained=[temp URLByAppendingPathComponent:@"retained-after-recovery.o"];
            check(RKRestoreObject(cache,k,retained),"recover completed cache entry");
            check(!RKRestoreObject(cache,k,retained),"restore refuses existing destination");
            check([RKFileSHA256(retained) isEqual:RKFileSHA256(obj)],"failed restore preserves destination");
            for(NSURL *child in [fm contentsOfDirectoryAtURL:temp includingPropertiesForKeys:nil options:0 error:NULL])
                check(![child.lastPathComponent hasPrefix:@".restore-"],"failed restore leaves no staging file");
            check(![RKObjectCacheStats(nil)[@"available"] boolValue],"disabled cache not reported available");
            NSURL *cacheLink=[temp URLByAppendingPathComponent:@"cache-link"];
            check([fm createSymbolicLinkAtURL:cacheLink withDestinationURL:cache error:NULL],"create linked cache root");
            check(!RKPrepareObjectCache(cacheLink,NULL)&&!RKClearObjectCache(cacheLink)&&
                  !RKStoreObject(cacheLink,k,obj)&&!RKRestoreObject(cacheLink,k,[temp URLByAppendingPathComponent:@"linked.o"])&&
                  ![RKObjectCacheStats(cacheLink)[@"available"] boolValue],"reject linked cache root");
            check(RKRestoreObject(cache,k,[temp URLByAppendingPathComponent:@"after-link-attempt.o"]),"linked cache rejection preserves original");
            NSURL *fileCache=[temp URLByAppendingPathComponent:@"file-cache"];
            writeText(fileCache,@"preserve");
            check(!RKPrepareObjectCache(fileCache,NULL)&&!RKClearObjectCache(fileCache),"reject regular file cache root");
            check([fm fileExistsAtPath:fileCache.path],"file cache preserved");

            // A tiny test budget exercises the production 512 MiB policy without allocating large files.
            NSURL *limited=[temp URLByAppendingPathComponent:@"limited-cache" isDirectory:YES];
            NSURL *other=[temp URLByAppendingPathComponent:@"other.o"];
            writeText(other,@"1234");
            NSString *k2=RKCacheKey(@[@"second"]),*k3=RKCacheKey(@[@"third"]);
            check(RKStoreObjectWithBudget(limited,k,obj,16),"store first 12 bytes");
            check(RKStoreObjectWithBudget(limited,k2,other,16),"fill remaining 4 bytes");
            NSURL *limitedEntry=[limited URLByAppendingPathComponent:k];
            writeText([limitedEntry URLByAppendingPathComponent:@"object.o"],@"badbadbadbad");
            NSURL *repaired=[temp URLByAppendingPathComponent:@"repaired.o"];
            check(!RKRestoreObject(limited,k,repaired),"corrupted full cache misses");
            check(RKStoreObjectWithBudget(limited,k,obj,16),"same-size repair at capacity");
            check(RKRestoreObject(limited,k,repaired),"repair at capacity restores object");
            check(!RKStoreObjectWithBudget(limited,k3,other,16),"new entry cannot exceed capacity");
            check(!RKStoreObjectWithBudget(limited,k2,obj,16),"larger replacement cannot exceed capacity");
            check(RKRestoreObject(limited,k2,[temp URLByAppendingPathComponent:@"other-restored.o"]),"rejected replacement preserves old entry");
            NSURL *lru=[temp URLByAppendingPathComponent:@"lru-cache" isDirectory:YES];
            check(RKStoreObjectEvictingWithBudget(lru,k,other,8),"LRU first");
            check(RKStoreObjectEvictingWithBudget(lru,k2,other,8),"LRU second");
            check([fm setAttributes:@{NSFileModificationDate:[NSDate dateWithTimeIntervalSince1970:10]} ofItemAtPath:[lru URLByAppendingPathComponent:k].path error:NULL],"set oldest");
            check([fm setAttributes:@{NSFileModificationDate:[NSDate dateWithTimeIntervalSince1970:20]} ofItemAtPath:[lru URLByAppendingPathComponent:k2].path error:NULL],"set second date");
            check(RKRestoreObject(lru,k,[temp URLByAppendingPathComponent:@"touch.o"]),"touch oldest entry");
            check(RKStoreObjectEvictingWithBudget(lru,k3,other,8),"LRU insert at capacity");
            check(!RKRestoreObject(lru,k2,[temp URLByAppendingPathComponent:@"evicted.o"]),"oldest untouched entry evicted");
            check(RKRestoreObject(lru,k,[temp URLByAppendingPathComponent:@"kept.o"]),"recently used entry retained");
            check([RKObjectCacheStats(lru)[@"bytes"] unsignedLongLongValue]==8,"cache byte statistics");
            check(RKClearObjectCache(lru),"clear cache");
            check([RKObjectCacheStats(lru)[@"entries"] unsignedIntegerValue]==0,"empty cache");
            check([fm fileExistsAtPath:source.path],"clear keeps project source");
            // One indexed session across a sequence of stores and a verified hit.
            NSURL *indexed=[temp URLByAppendingPathComponent:@"indexed-cache" isDirectory:YES];
            RKObjectCacheSession *session=[RKObjectCacheSession openCache:indexed budget:8 evict:YES recoverPending:YES removed:NULL];
            check(session!=nil,"open indexed cache");
            check([session storeKey:k object:other]&&[session storeKey:k2 object:other],"index fill");
            // Ensure a deterministic LRU order even on coarse clocks by waiting briefly.
            [NSThread sleepForTimeInterval:0.01];
            check([session restoreKey:k to:[temp URLByAppendingPathComponent:@"index-hit.o"]],"index touch");
            check([session storeKey:k3 object:other],"index eviction");
            check(![session restoreKey:k2 to:[temp URLByAppendingPathComponent:@"index-evicted.o"]],"index evicts untouched key");
            NSDictionary *sessionStats=[session stats],*diskStats=RKObjectCacheStats(indexed);
            check([sessionStats[@"directory_scans"] unsignedIntegerValue]==1&&[sessionStats[@"evictions"] unsignedIntegerValue]==1,"one initial scan and one eviction");
            check([sessionStats[@"bytes"] isEqual:diskStats[@"bytes"]]&&[sessionStats[@"entries"] isEqual:diskStats[@"entries"]],"index/disk agreement");
            RKObjectCacheSession *reopened=[RKObjectCacheSession openCache:indexed budget:8 evict:YES recoverPending:YES removed:NULL];
            check([reopened restoreKey:k3 to:[temp URLByAppendingPathComponent:@"index-reopened.o"]],"reopened session reuses committed entry");
            // A corrupted object still misses and is repaired under the same key.
            writeText([[indexed URLByAppendingPathComponent:k3] URLByAppendingPathComponent:@"object.o"],@"oops");
            check(![reopened restoreKey:k3 to:[temp URLByAppendingPathComponent:@"index-corrupt.o"]],"index retains hash verification");
            check([reopened storeKey:k3 object:other],"index same-size repair at capacity");
            check([reopened restoreKey:k3 to:[temp URLByAppendingPathComponent:@"index-repaired.o"]],"index repaired hit");
            NSURL *external=[temp URLByAppendingPathComponent:@"external-cache" isDirectory:YES];
            RKObjectCacheSession *stale=[RKObjectCacheSession openCache:external budget:8 evict:YES recoverPending:YES removed:NULL];
            check(RKStoreObject(external,k,other),"unexpected external insertion fixture");
            check(![stale storeKey:k object:other]&&![[stale stats][@"available"] boolValue],"stale index rejects unexpected entry");
            check(RKRestoreObject(external,k,[temp URLByAppendingPathComponent:@"external-kept.o"]),"unexpected entry preserved");
            puts("Project manifest and persistent object cache regression checks passed");
        } @finally {[fm removeItemAtURL:temp error:NULL];}
    }
    return 0;
}
