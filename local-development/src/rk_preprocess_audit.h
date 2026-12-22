#pragma once
#include "rk_perf_policy.h"
#include <sys/stat.h>
#include <errno.h>
// An observation-only experiment. Never restores or skips a preprocessor output.
// The dependency trace can miss negative include probes, volatile macros, external
// file changes and concurrent edits. Matching signatures do not prove safety.
#define RK_AUDIT_MAX_ROWS 4096u
#define RK_AUDIT_MAX_FILE (2ull*1024*1024)
#define RK_AUDIT_MAX_LOCAL_BYTES (64ull*1024*1024)
static NSMutableDictionary *RKStartPreprocessAudit(NSURL *project,NSURL *sdk,NSString *sdkVersion,
                                                    NSString *compilerHash,NSMutableDictionary *report){
    if(report[@"benchmark_closed_override"]||![NSUserDefaults.standardUserDefaults boolForKey:@"RKPreprocessAudit"]||!compilerHash)return nil;
    NSMutableDictionary *stats=[@{@"mode":@"shadow_only_no_skips",@"new":@0,@"fingerprint_changed":@0,
        @"same_fingerprint_same_output":@0,@"same_fingerprint_different_output":@0,@"unavailable":@0,
        @"output_changed":@0,@"saved":@NO,@"local_bytes_hashed":@0,@"external_contents_hashed":@NO} mutableCopy];
    report[@"preprocess_audit"]=stats;
    @try {
        NSURL *dir=[NSFileManager.defaultManager URLsForDirectory:NSCachesDirectory inDomains:NSUserDomainMask].firstObject;
        if(!dir)return nil;
        NSString *scope=RKCacheKey(@[@"RK-audit-scope-v1",compilerHash,project.path,sdkVersion,sdk.path]);
        if(!scope)return nil;
        NSString *name=@"RecompKit-PreprocessAudit-v1.json";
        NSURL *url=[dir URLByAppendingPathComponent:name];
        NSURL *existing=RKProjectChild(dir,name,NO);
        NSDictionary *old=nil;
        NSNumber *size=nil;
        if(existing&&[existing getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]&&size.unsignedLongLongValue<=RK_AUDIT_MAX_FILE){
            NSData *data=[NSData dataWithContentsOfURL:existing];
            if(data.length&&data.length<=RK_AUDIT_MAX_FILE){
                id json=[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
                if([json isKindOfClass:NSDictionary.class]&&[json[@"scope"] isEqual:scope]&&
                   [json[@"rows"] isKindOfClass:NSDictionary.class]&&[json[@"rows"] count]<=RK_AUDIT_MAX_ROWS)old=json[@"rows"];
            }
        }
        stats[@"previous_rows"]=@(old.count);
        return [@{@"scope":scope,@"url":url,@"old":old?:@{},@"rows":[NSMutableDictionary dictionary],
                  @"stats":stats} mutableCopy];
    } @catch(NSException *ex){(void)ex;stats[@"initialization_failed"]=@YES;return nil;}
}
static BOOL RKShadowObserveUnit(NSMutableDictionary *audit,NSURL *project,NSString *source,NSString *lang,
                                 NSArray *args,NSArray *paths,NSString *preHash){
    if(!paths.count||paths.count>8192)return NO;
    NSMutableDictionary *rows=audit[@"rows"],*stats=audit[@"stats"];
    if(rows.count>=RK_AUDIT_MAX_ROWS)return NO;
    NSString *key=RKCacheKey(@[source,lang]);
    if(!key||rows[key])return NO;
    NSString *prefix=[project.path stringByAppendingString:@"/"];
    NSMutableOrderedSet *local=[NSMutableOrderedSet orderedSetWithObject:source];
    NSMutableArray *fields=[@[@"RK-shadow-v1",source,lang,[NSString stringWithFormat:@"%lu",(unsigned long)args.count]] mutableCopy];
    [fields addObjectsFromArray:args];
    [fields addObject:[NSString stringWithFormat:@"%lu",(unsigned long)paths.count]];
    for(NSString *path in paths){
        [fields addObject:path];
        if([path hasPrefix:prefix])[local addObject:[path substringFromIndex:prefix.length]];
    }
    for(NSString *relative in local){
        NSURL *file=RKProjectChild(project,relative,NO);
        NSNumber *size=nil;
        if(!file||![file getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||!size)return NO;
        uint64_t already=[stats[@"local_bytes_hashed"] unsignedLongLongValue],bytes=size.unsignedLongLongValue;
        if(bytes>8ull*1024*1024||already>RK_AUDIT_MAX_LOCAL_BYTES||bytes>RK_AUDIT_MAX_LOCAL_BYTES-already)return NO;
        stats[@"local_bytes_hashed"]=@(already+bytes);
        NSString *sha=RKFileSHA256(file);if(!sha)return NO;
        [fields addObjectsFromArray:@[relative,sha]];
    }
    NSString *fingerprint=RKCacheKey(fields);if(!fingerprint)return NO;
    id prior=audit[@"old"][key];
    BOOL valid=[prior isKindOfClass:NSDictionary.class]&&[prior[@"fingerprint"] isKindOfClass:NSString.class]&&
        [prior[@"pp_sha256"] isKindOfClass:NSString.class]&&[prior[@"fingerprint"] length]==64&&[prior[@"pp_sha256"] length]==64;
    BOOL sameOutput=valid&&[prior[@"pp_sha256"] isEqual:preHash];
    RKShadowState state=RKClassifyShadow(valid,valid&&[prior[@"fingerprint"] isEqual:fingerprint],sameOutput);
    NSString *bucket=@[@"new",@"fingerprint_changed",@"same_fingerprint_same_output",@"same_fingerprint_different_output"][state];
    stats[bucket]=@([stats[bucket] unsignedIntegerValue]+1);
    if(valid&&!sameOutput)stats[@"output_changed"]=@([stats[@"output_changed"] unsignedIntegerValue]+1);
    rows[key]=@{@"fingerprint":fingerprint,@"pp_sha256":preHash};
    return YES;
}
static void RKObservePreprocess(NSMutableDictionary *audit,NSURL *project,NSString *source,NSString *lang,
                                NSArray *args,NSArray *paths,NSString *preHash){
    if(!audit)return;
    BOOL ok=NO;
    @try {ok=RKShadowObserveUnit(audit,project,source,lang,args,paths,preHash);}
    @catch(NSException *ex){(void)ex;}
    if(!ok){NSMutableDictionary *stats=audit[@"stats"];stats[@"unavailable"]=@([stats[@"unavailable"] unsignedIntegerValue]+1);}
}
static void RKFinishPreprocessAudit(NSMutableDictionary *audit){
    if(!audit)return;
    @try {
        NSURL *url=audit[@"url"];
        struct stat st;
        // Never follow a pre-existing nonregular destination, even a dangling link.
        if(lstat(url.fileSystemRepresentation,&st)==0){if(!S_ISREG(st.st_mode))return;}
        else if(errno!=ENOENT)return;
        NSData *bytes=[NSJSONSerialization dataWithJSONObject:@{@"scope":audit[@"scope"],@"rows":audit[@"rows"]}
                                                      options:NSJSONWritingSortedKeys error:NULL];
        if(bytes.length&&bytes.length<=RK_AUDIT_MAX_FILE&&[bytes writeToURL:url options:NSDataWritingAtomic error:NULL])
            audit[@"stats"][@"saved"]=@YES;
    } @catch(NSException *ex){(void)ex;}
}
