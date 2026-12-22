#pragma once
#import <Foundation/Foundation.h>
#import <CommonCrypto/CommonDigest.h>
#include "rk_workspace_io.h"
#include "rk_configure.h"
static BOOL RKGeneratedAbsent(NSURL *url){
    struct stat st;return url.isFileURL&&lstat(url.fileSystemRepresentation,&st)!=0&&errno==ENOENT;
}
static NSData *RKGeneratedRead(NSURL *root,NSString *relative){
    NSMutableData *data=[NSMutableData dataWithLength:RK_EDIT_LIMIT];size_t n=0;
    if(RKEditRead(root.fileSystemRepresentation,relative.UTF8String,data.mutableBytes,data.length,&n)!=RK_EDIT_OK)return nil;
    data.length=n;return data;
}
static NSString *RKGeneratedHash(NSData *data){
    if(!data)return nil;
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];CC_SHA256(data.bytes,(CC_LONG)data.length,hash);
    NSMutableString *hex=[NSMutableString string];for(unsigned i=0;i<sizeof(hash);i++)[hex appendFormat:@"%02x",hash[i]];
    return hex;
}
static NSString *RKGeneratedError(NSString **why,NSString *text){if(why)*why=text;return nil;}
static BOOL RKGeneratedOutputPath(NSString *p){
    if(![p isKindOfClass:NSString.class]||!RKEditPathAllowed(p.UTF8String))return NO;
    if(!([p hasPrefix:@"generated/"]||[p hasPrefix:@"gen/"]))return NO;
    return [@[@"h",@"hh",@"hpp",@"hxx",@"c",@"cc",@"cpp",@"cxx",@"m",@"mm",@"metal",@"txt"] containsObject:p.pathExtension.lowercaseString];
}
static NSData *RKGeneratedRender(NSURL *root,NSDictionary *item,NSString **why){
    NSString *op=item[@"op"];NSString *text=nil;
    if([op isEqual:@"write"]&&[item[@"content"] isKindOfClass:NSString.class])text=item[@"content"];
    else if([op isEqual:@"copy"]||[op isEqual:@"configure"]){
        NSString *from=item[@"from"];
        if(![from isKindOfClass:NSString.class]||RKGeneratedOutputPath(from)){RKGeneratedError(why,@"Generated inputs cannot depend on another generated output.");return nil;}
        NSData *bytes=RKGeneratedRead(root,from);text=bytes?[[NSString alloc] initWithData:bytes encoding:NSUTF8StringEncoding]:nil;
    }
    if(!text){RKGeneratedError(why,@"Unsupported operation or missing UTF-8 input.");return nil;}
    text=[text stringByReplacingOccurrencesOfString:@"\r\n" withString:@"\n"];
    if(![op isEqual:@"configure"])return [text dataUsingEncoding:NSUTF8StringEncoding];
    id vars=item[@"vars"]?:@{};if(![vars isKindOfClass:NSDictionary.class]||[vars count]>128){RKGeneratedError(why,@"Invalid configure variables.");return nil;}
    RKConfigureVar values[128];NSUInteger n=0;
    for(id name in vars){
        id val=vars[name];if(![name isKindOfClass:NSString.class]||![val isKindOfClass:NSString.class]||![name UTF8String]||![val UTF8String]||strlen([name UTF8String])!=[name lengthOfBytesUsingEncoding:NSUTF8StringEncoding]||strlen([val UTF8String])!=[val lengthOfBytesUsingEncoding:NSUTF8StringEncoding]){RKGeneratedError(why,@"Configure variables must be NUL-free strings.");return nil;}
        values[n++]=(RKConfigureVar){[name UTF8String],[val UTF8String]};
    }
    NSMutableData *out=[NSMutableData dataWithLength:RK_EDIT_LIMIT];size_t amount=0;
    if(RKConfigureRender(text.UTF8String,[text lengthOfBytesUsingEncoding:NSUTF8StringEncoding],values,n,out.mutableBytes,out.length,&amount)){
        RKGeneratedError(why,@"Unsupported configure syntax, unresolved @VAR@ or output too large.");return nil;
    }
    out.length=amount;return out;
}
// Restricted, opt-in generated-file specification. No command execution.
// All outputs are planned and checked before any write; each file and lock
// are published atomically, but the batch is not a filesystem transaction.
static NSDictionary *RKGeneratedPrepare(NSURL *root,BOOL write,NSString **why){
    if(why)*why=nil;
    NSData *specData=RKGeneratedRead(root,@"generated-spec.json");
    id spec=specData?[NSJSONSerialization JSONObjectWithData:specData options:0 error:NULL]:nil;
    if(![spec isKindOfClass:NSDictionary.class]||![spec[@"schema"] isEqual:@1]||[spec count]!=2||![spec[@"outputs"] isKindOfClass:NSArray.class]||![spec[@"outputs"] count]||[spec[@"outputs"] count]>256){
        RKGeneratedError(why,@"Expected generated-spec.json with schema 1 and 1–256 outputs.");return nil;
    }
    NSData *lockData=RKGeneratedRead(root,@"generated.lock.json");
    NSURL *lockURL=[root URLByAppendingPathComponent:@"generated.lock.json"];
    id lock=lockData?[NSJSONSerialization JSONObjectWithData:lockData options:0 error:NULL]:@{};
    if(![lock isKindOfClass:NSDictionary.class]||(!lockData&&!RKGeneratedAbsent(lockURL))){RKGeneratedError(why,@"Invalid generated lock.");return nil;}
    NSMutableArray *rows=[NSMutableArray array];NSMutableDictionary *hashes=[NSMutableDictionary dictionary];NSMutableSet *seen=[NSMutableSet set];
    NSUInteger total=0,changed=0;
    for(id item in spec[@"outputs"]){
        if(![item isKindOfClass:NSDictionary.class]){RKGeneratedError(why,@"Invalid generated output.");return nil;}
        NSString *path=item[@"path"];
        if(!RKGeneratedOutputPath(path)||[seen containsObject:path.lowercaseString]||!RKProjectChild(root,path.stringByDeletingLastPathComponent,YES)){RKGeneratedError(why,@"Generated output must be unique, under gen/ or generated/, with existing real parent directory.");return nil;}
        [seen addObject:path.lowercaseString];
        NSData *next=RKGeneratedRender(root,item,why);if(!next||next.length>RK_EDIT_LIMIT||next.length>8*1024*1024-total){if(why&&!*why)*why=@"Generated output exceeds byte limit.";return nil;}
        total+=next.length;
        NSData *old=RKGeneratedRead(root,path);NSURL *url=[root URLByAppendingPathComponent:path];
        if(!old&&!RKGeneratedAbsent(url)){RKGeneratedError(why,[@"Unreadable generated file: " stringByAppendingString:path]);return nil;}
        NSString *hash=RKGeneratedHash(next);hashes[path]=hash;
        BOOL same=old&&[old isEqualToData:next];
        if(!same){
            changed++;
            if(!write){RKGeneratedError(why,[@"Missing or stale generated file: " stringByAppendingString:path]);return nil;}
            if(old&&![RKGeneratedHash(old) isEqual:lock[path]]){RKGeneratedError(why,[@"Refusing to overwrite manually changed generated file: " stringByAppendingString:path]);return nil;}
        }
        [rows addObject:@{@"path":path,@"next":next,@"old":old?:NSNull.null,@"same":@(same)}];
    }
    if(write){
        for(NSDictionary *row in rows){
            if([row[@"same"] boolValue])continue;
            NSString *p=row[@"path"];NSData *next=row[@"next"];id old=row[@"old"];
            NSString *token=NSUUID.UUID.UUIDString;
            int rc=old==NSNull.null?RKEditPublishNew(root.fileSystemRepresentation,p.UTF8String,next.bytes,next.length,token.UTF8String):
                RKEditSave(root.fileSystemRepresentation,p.UTF8String,[old bytes],[old length],next.bytes,next.length,token.UTF8String);
            if(rc){RKGeneratedError(why,[@"Could not publish output; earlier files may have been written: " stringByAppendingString:p]);return nil;}
        }
        NSData *next=[NSJSONSerialization dataWithJSONObject:hashes options:NSJSONWritingPrettyPrinted|NSJSONWritingSortedKeys error:NULL];
        NSString *token=NSUUID.UUID.UUIDString;
        int rc=next?(lockData?RKEditSave(root.fileSystemRepresentation,"generated.lock.json",lockData.bytes,lockData.length,next.bytes,next.length,token.UTF8String):
            RKEditPublishNew(root.fileSystemRepresentation,"generated.lock.json",next.bytes,next.length,token.UTF8String)):RK_EDIT_IO;
        if(rc){RKGeneratedError(why,@"Output files prepared, but lock was not saved; check files before retrying.");return nil;}
    }
    return @{@"outputs":@(rows.count),@"changed":@(changed),@"bytes":@(total),@"sha256":hashes};
}
