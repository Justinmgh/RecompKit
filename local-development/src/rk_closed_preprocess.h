#pragma once
#include "rk_closed_scan.h"
#include <sys/stat.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
// Restricted opt-in cache. All transitive inputs must be local and provable.
// A cache miss is populated only after real Clang dependency capture agrees.
static int RKClosedCollect(const char *name,size_t n,void *ctx){
    NSMutableArray *names=(__bridge NSMutableArray *)ctx;
    if(names.count>=256)return 1;
    NSString *s=[[NSString alloc] initWithBytes:name length:n encoding:NSASCIIStringEncoding];
    if(!s)return 1;[names addObject:s];return 0;
}
static BOOL RKClosedVisit(NSURL *project,NSString *rel,NSArray *dirs,NSMutableDictionary *hashes,NSMutableSet *active,NSUInteger *bytes,NSMutableDictionary *memo,NSMutableDictionary *stats){
    if([active containsObject:rel])return NO;
    if(hashes[rel])return YES;
    if(hashes.count+active.count>=256||active.count>=32)return NO;
    NSURL *file=RKProjectChild(project,rel,NO);
    struct stat st;
    if(!file||lstat(file.fileSystemRepresentation,&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1||
       st.st_size<=0||st.st_size>1024*1024||(NSUInteger)st.st_size>4*1024*1024-*bytes)return NO;
    NSMutableData *data=[NSMutableData dataWithLength:(NSUInteger)st.st_size];
    if(!data)return NO;
    int fd=open(file.fileSystemRepresentation,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0)return NO;
    struct stat actual;BOOL readOK=fstat(fd,&actual)==0&&S_ISREG(actual.st_mode)&&actual.st_nlink==1&&
        actual.st_dev==st.st_dev&&actual.st_ino==st.st_ino&&actual.st_size==st.st_size;
    size_t off=0;
    while(readOK&&off<data.length){
        ssize_t n=read(fd,(unsigned char *)data.mutableBytes+off,data.length-off);
        if(n<0&&errno==EINTR)continue;
        if(n<=0){readOK=NO;break;}off+=(size_t)n;
    }
    unsigned char extra;
    if(readOK&&read(fd,&extra,1)!=0)readOK=NO;
    if(fstat(fd,&actual)||actual.st_size!=st.st_size||actual.st_mtimespec.tv_sec!=st.st_mtimespec.tv_sec||
       actual.st_mtimespec.tv_nsec!=st.st_mtimespec.tv_nsec)readOK=NO;
    close(fd);if(!readOK)return NO;
    *bytes+=data.length;
    // Per-run reuse only after a fresh bounded read and exact byte comparison.
    // Always resolve includes again to catch missing or shadowing files.
    NSDictionary *prior=memo[rel];
    NSArray *names=nil;
    NSString *hex=nil;
    if(prior&&[data isEqualToData:prior[@"data"]]){
        names=prior[@"names"];hex=prior[@"digest"];
        stats[@"scan_reuses"]=@([stats[@"scan_reuses"] unsignedIntegerValue]+1);
        stats[@"hash_bytes_saved"]=@([stats[@"hash_bytes_saved"] unsignedLongLongValue]+data.length);
    }else{
        NSMutableArray *items=[NSMutableArray array];
        if(!RKClosedScan(data.bytes,data.length,RKClosedCollect,(__bridge void *)items))return NO;
        names=[items copy];
        unsigned char hash[CC_SHA256_DIGEST_LENGTH];CC_SHA256(data.bytes,(CC_LONG)data.length,hash);
        char encoded[65];const char *digits="0123456789abcdef";
        for(unsigned i=0;i<sizeof(hash);i++){encoded[2*i]=digits[hash[i]>>4];encoded[2*i+1]=digits[hash[i]&15];}
        encoded[64]=0;hex=[NSString stringWithUTF8String:encoded];
        NSUInteger used=[stats[@"memo_bytes"] unsignedIntegerValue];
        if(!prior&&memo.count<1024&&data.length<=4*1024*1024-used&&names.count<=32){
            memo[rel]=@{@"data":[data copy],@"names":names,@"digest":hex};
            stats[@"memo_bytes"]=@(used+data.length);
        }
        stats[@"fresh_scans"]=@([stats[@"fresh_scans"] unsignedIntegerValue]+1);
    }
    [active addObject:rel];
    NSString *parent=[rel stringByDeletingLastPathComponent];
    NSMutableOrderedSet *search=[NSMutableOrderedSet orderedSetWithObject:parent?:@""];
    [search addObjectsFromArray:dirs];
    for(NSString *name in names){
        NSString *found=nil;
        for(NSString *dir in search){
            NSString *candidate=dir.length?[dir stringByAppendingPathComponent:name]:name;
            NSURL *url=[project URLByAppendingPathComponent:candidate];
            struct stat v;
            if(lstat(url.fileSystemRepresentation,&v)){if(errno==ENOENT)continue;return NO;}
            if(found||!S_ISREG(v.st_mode)||!RKProjectChild(project,candidate,NO))return NO;
            found=candidate;
        }
        if(!found||!RKClosedVisit(project,found,dirs,hashes,active,bytes,memo,stats))return NO;
    }
    [active removeObject:rel];hashes[rel]=hex;return YES;
}
static BOOL RKClosedEnvironmentAllowed(void){
    // Avoid driver environment overrides that could inject hidden inputs/flags.
    const char *names[]={"CPATH","C_INCLUDE_PATH","CPLUS_INCLUDE_PATH","OBJC_INCLUDE_PATH","OBJCPLUS_INCLUDE_PATH",
        "CCC_OVERRIDE_OPTIONS","CLANG_CONFIG_FILE_SYSTEM_DIR","CLANG_CONFIG_FILE_USER_DIR",
        "SDKROOT","MACOSX_DEPLOYMENT_TARGET","IPHONEOS_DEPLOYMENT_TARGET","SOURCE_DATE_EPOCH"};
    for(size_t i=0;i<sizeof(names)/sizeof(names[0]);i++){const char *v=getenv(names[i]);if(v&&*v)return NO;}
    return YES;
}
static NSDictionary *RKClosedSignature(NSURL *project,NSString *source,NSString *lang,NSArray *base,NSArray *flags,NSArray *options,NSString *compilerHash,NSMutableDictionary *memo,NSMutableDictionary *stats){
    if(![@[@"c",@"c++"] containsObject:lang]||options.count||!compilerHash)return nil;
    @try {
        NSMutableArray *dirs=[NSMutableArray array];
        NSString *prefix=[project.path stringByAppendingString:@"/"];
        for(NSUInteger i=0;i<flags.count;i++){
            NSString *flag=flags[i];
            if([flag isEqual:@"-I"]){
                if(++i>=flags.count||![flags[i] hasPrefix:prefix])return nil;
                NSString *dir=[flags[i] substringFromIndex:prefix.length];
                if(!RKProjectChild(project,dir,YES))return nil;
                [dirs addObject:dir];
            }else if([flag hasPrefix:@"-D"]){
                NSString *body=[flag substringFromIndex:2];
                if([body containsString:@"__"]||[body hasPrefix:@"_Pragma"]||
                   [body rangeOfString:@"\\A[A-Za-z_][A-Za-z_0-9]*=[0-9]+\\z" options:NSRegularExpressionSearch].location==NSNotFound)return nil;
            }else return nil; // forced includes or any other option
        }
        NSMutableDictionary *hashes=[NSMutableDictionary dictionary];
        NSUInteger bytes=0;
        if(!RKClosedVisit(project,source,dirs,hashes,[NSMutableSet set],&bytes,memo,stats))return nil;
        NSMutableArray *fields=[@[@"RK-closed-preprocess-v1",compilerHash,project.path,source,lang,
                                 [NSString stringWithFormat:@"%lu",(unsigned long)base.count]] mutableCopy];
        [fields addObjectsFromArray:base];
        [fields addObject:[NSString stringWithFormat:@"%lu",(unsigned long)flags.count]];
        [fields addObjectsFromArray:flags];
        NSArray *paths=[hashes.allKeys sortedArrayUsingSelector:@selector(compare:)];
        NSMutableArray *absolute=[NSMutableArray array];
        for(NSString *path in paths){[fields addObjectsFromArray:@[path,hashes[path]]];[absolute addObject:[project.path stringByAppendingPathComponent:path]];}
        NSString *key=RKCacheKey(fields);
        return key?@{@"key":key,@"paths":absolute,@"bytes":@(bytes)}:nil;
    }@catch(NSException *ex){(void)ex;return nil;}
}
static NSURL *RKClosedCacheURL(void){return [RKObjectCacheURL().URLByDeletingLastPathComponent URLByAppendingPathComponent:@"ClosedPreprocess-v1" isDirectory:YES];}
static BOOL RKClosedTraceMatches(NSDictionary *signature,NSArray *paths){
    if(!signature||!paths.count)return NO;
    return [[NSSet setWithArray:signature[@"paths"]] isEqualToSet:[NSSet setWithArray:paths]];
}
static int RKClosedPolicySelfTest(NSURL *root,NSMutableDictionary *report){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *dir=[root URLByAppendingPathComponent:[@"closed-policy-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    if(![fm createDirectoryAtURL:dir withIntermediateDirectories:NO attributes:nil error:NULL])return 10;
    @try {
        NSURL *source=[dir URLByAppendingPathComponent:@"unit.cpp"],*header=[dir URLByAppendingPathComponent:@"factor.h"];
        NSURL *inc=[dir URLByAppendingPathComponent:@"inc" isDirectory:YES];
        if(![fm createDirectoryAtURL:inc withIntermediateDirectories:NO attributes:nil error:NULL])return 10;
        BOOL (^write)(NSURL *,NSString *)=^BOOL(NSURL *url,NSString *content){return [content writeToURL:url atomically:YES encoding:NSUTF8StringEncoding error:NULL];};
        if(!write(source,@"#include \"factor.h\"\nint f(){return K;}\n")||!write(header,@"#pragma once\n#define K 7\n"))return 10;
        NSMutableDictionary *memo=[NSMutableDictionary dictionary],*stats=[NSMutableDictionary dictionary];
        NSDictionary *(^sig)(void)=^NSDictionary *{
            return RKClosedSignature(dir,@"unit.cpp",@"c++",@[@"test"],@[@"-I",inc.path],@[],@"test-compiler",memo,stats);
        };
        NSDictionary *a=sig(),*b=sig();
        if([stats[@"scan_reuses"] unsignedIntegerValue]!=2||!a||![a[@"key"] isEqual:b[@"key"]]||[a[@"paths"] count]!=2)return 10;
        if(!write(header,@"#pragma once\n#define K 8\n"))return 10;
        NSDictionary *c=sig();if(!c||[c[@"key"] isEqual:a[@"key"]])return 10;
        if(!write(header,@"#pragma once\n#define K 7\n")||![sig()[@"key"] isEqual:a[@"key"]])return 10;
        NSURL *shadow=[inc URLByAppendingPathComponent:@"factor.h"];
        if(!write(shadow,@"#define K 9\n")||sig())return 10;
        if(![fm removeItemAtURL:shadow error:NULL])return 10;
        if(!write(source,@"#if __has_include(\"new.h\")\n#endif\n")||sig())return 10;
        if(!write(source,@"#include <vector>\n")||sig())return 10;
        if(!write(source,@"const char *s=__TIME__;\n")||sig())return 10;
        if(!write(source,@"#include \"missing.h\"\n")||sig())return 10;
        report[@"closed_policy_test"]=@{@"memo_reuse_and_restore":@YES,@"unchanged":@YES,@"header_invalidates":@YES,@"ambiguous_rejected":@YES,
            @"negative_probe_rejected":@YES,@"external_rejected":@YES,@"volatile_rejected":@YES,@"missing_rejected":@YES};
        return 0;
    }@finally{[fm removeItemAtURL:dir error:NULL];}
}
