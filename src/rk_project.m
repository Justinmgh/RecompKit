#import "rk_project.h"
#import <CommonCrypto/CommonDigest.h>
#import <CoreFoundation/CoreFoundation.h>
#include <stdio.h>
#include <stdint.h>
#include <sys/stat.h>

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
NSString *RKSourceLanguage(NSString *source) {
    return @{@"c":@"c",@"cc":@"c++",@"cpp":@"c++",@"cxx":@"c++",@"m":@"objective-c",@"mm":@"objective-c++"}[source.pathExtension.lowercaseString];
}
NSString *RKPreprocessedLanguage(NSString *language) {
    return @{@"c":@"cpp-output",@"c++":@"c++-cpp-output",@"objective-c":@"objective-c-cpp-output",@"objective-c++":@"objective-c++-cpp-output"}[language];
}
static NSDictionary *Reject(NSString **diagnostic, NSString *reason) {
    if (diagnostic) *diagnostic=reason;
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
    id input=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
    if (![input isKindOfClass:NSDictionary.class]) return Reject(diagnostic,@"Manifest must be a JSON object.");
    NSDictionary *d=input;
    NSSet *allowed=[NSSet setWithArray:@[@"schema",@"name",@"bundle_id",@"version",@"build",@"sources",@"include_dirs",@"defines",@"optimization",@"frameworks"]];
    for (NSString *key in d) if (![allowed containsObject:key])
        return Reject(diagnostic,[NSString stringWithFormat:@"Unsupported manifest key: %@",key]);
    if (![d[@"schema"] isKindOfClass:NSNumber.class] || CFGetTypeID((__bridge CFTypeRef)d[@"schema"])==CFBooleanGetTypeID() || ![d[@"schema"] isEqual:@1])
        return Reject(diagnostic,@"Manifest schema must be 1.");
    if (!Match(d[@"name"],@"\\A[A-Za-z][A-Za-z0-9_-]*\\z",64) ||
        !Match(d[@"bundle_id"],@"\\A[A-Za-z0-9-]+(?:\\.[A-Za-z0-9-]+)+\\z",128))
        return Reject(diagnostic,@"Invalid name or reverse-DNS bundle_id.");
    if([@[@"dev.recompkit.builder",@"dev.recompkit.localtest"] containsObject:[d[@"bundle_id"] lowercaseString]])
        return Reject(diagnostic,@"Reserved RecompKit bundle identifier.");
    id version=d[@"version"]?:@"1.0", build=d[@"build"]?:@"1";
    if (!Match(version,@"\\A[0-9]+(?:\\.[0-9]+){1,2}\\z",20) || !Match(build,@"\\A[1-9][0-9]{0,8}\\z",9))
        return Reject(diagnostic,@"Invalid version or build.");
    NSArray *sources=d[@"sources"];
    if (![sources isKindOfClass:NSArray.class] || !sources.count || sources.count>512)
        return Reject(diagnostic,@"sources must list 1–512 project source paths.");
    NSMutableSet *seen=[NSMutableSet set];
    for (id source in sources) {
        if (!Relative(source) || !RKSourceLanguage(source) || !RKProjectChild(root,source,NO) || [seen containsObject:source])
            return Reject(diagnostic,[NSString stringWithFormat:@"Invalid, missing, linked or duplicate source: %@",source]);
        [seen addObject:source];
    }
    NSArray *includes=d[@"include_dirs"]?:@[];
    if (![includes isKindOfClass:NSArray.class] || includes.count>128)
        return Reject(diagnostic,@"include_dirs must be an array of up to 128 directories.");
    for (id path in includes) if (!RKProjectChild(root,path,YES))
        return Reject(diagnostic,[NSString stringWithFormat:@"Invalid or missing include directory: %@",path]);
    NSDictionary *defines=d[@"defines"]?:@{};
    if (![defines isKindOfClass:NSDictionary.class] || defines.count>128)
        return Reject(diagnostic,@"defines must be an object with up to 128 entries.");
    for (id key in defines) {
        id v=defines[key];
        if (!Match(key,@"\\A[A-Za-z_][A-Za-z0-9_]*\\z",128) || ![v isKindOfClass:NSString.class] ||
            [v length]>1024 || [v rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location!=NSNotFound)
            return Reject(diagnostic,@"Invalid macro name or value (use strings).");
    }
    id optimization=d[@"optimization"]?:@"1";
    if (![@[@"0",@"1",@"2",@"3",@"s",@"z"] containsObject:optimization])
        return Reject(diagnostic,@"optimization must be 0, 1, 2, 3, s or z as a string.");
    NSArray *frameworks=d[@"frameworks"]?:@[@"UIKit",@"Foundation"];
    if (![frameworks isKindOfClass:NSArray.class] || frameworks.count>32)
        return Reject(diagnostic,@"frameworks must be an array of up to 32 SDK framework names.");
    for (id name in frameworks) if (!Match(name,@"\\A[A-Za-z][A-Za-z0-9_]*\\z",64))
        return Reject(diagnostic,@"Invalid SDK framework name.");
    return @{@"schema":@1,@"name":d[@"name"],@"bundle_id":d[@"bundle_id"],@"version":version,@"build":build,
             @"sources":sources,@"include_dirs":includes,@"defines":defines,@"optimization":optimization,@"frameworks":frameworks};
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
static NSURL *Entry(NSURL *cache,NSString *key) {
    return Match(key,@"\\A[0-9a-f]{64}\\z",64)?[cache URLByAppendingPathComponent:key isDirectory:YES]:nil;
}
BOOL RKRestoreObject(NSURL *cache, NSString *key, NSURL *destination) {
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
    if(![fm copyItemAtURL:object toURL:destination error:NULL])return NO;
    if(![RKFileSHA256(destination) isEqualToString:expected]){
        [fm removeItemAtURL:destination error:NULL];return NO;
    }
    return YES;
}
BOOL RKStoreObject(NSURL *cache, NSString *key, NSURL *object) {
    return RKStoreObjectWithBudget(cache,key,object,512ull*1024*1024);
}
BOOL RKStoreObjectWithBudget(NSURL *cache, NSString *key, NSURL *object, unsigned long long budget) {
    NSURL *entry=Entry(cache,key);
    if(!entry)return NO;
    NSFileManager *fm=NSFileManager.defaultManager;
    if(![fm createDirectoryAtURL:cache withIntermediateDirectories:YES attributes:nil error:NULL])return NO;
    NSNumber *size=nil;
    if(![object getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||!size.unsignedLongLongValue||
       size.unsignedLongLongValue>64ull*1024*1024)return NO;
    // Budget the final object bytes, excluding the entry being repaired.
    // Remove that entry before staging, so replacement does not exceed the budget.
    uint64_t used=0;NSArray *children=[fm contentsOfDirectoryAtURL:cache includingPropertiesForKeys:nil options:0 error:NULL];
    if(!children)return NO;
    for(NSURL *child in children){
        if([child.lastPathComponent hasPrefix:@".pending-"]){[fm removeItemAtURL:child error:NULL];continue;}
        if([child.lastPathComponent isEqualToString:key])continue;
        if(!RKProjectChild(cache,child.lastPathComponent,YES))continue;
        NSURL *candidate=RKProjectChild(child,@"object.o",NO);
        NSNumber *bytes=nil;
        if([candidate getResourceValue:&bytes forKey:NSURLFileSizeKey error:NULL]){
            if(bytes.unsignedLongLongValue>budget-used)return NO;
            used+=bytes.unsignedLongLongValue;
        }
    }
    if(size.unsignedLongLongValue>budget-used)return NO;
    NSString *hash=RKFileSHA256(object);
    if(!hash)return NO;
    // The old entry is disposable cache data, never a project input.
    if([fm fileExistsAtPath:entry.path] && ![fm removeItemAtURL:entry error:NULL])return NO;
    NSURL *tmp=[cache URLByAppendingPathComponent:[@".pending-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    if(![fm createDirectoryAtURL:tmp withIntermediateDirectories:NO attributes:nil error:NULL])return NO;
    BOOL ok=[fm copyItemAtURL:object toURL:[tmp URLByAppendingPathComponent:@"object.o"] error:NULL] &&
        [hash writeToURL:[tmp URLByAppendingPathComponent:@"sha256"] atomically:YES encoding:NSUTF8StringEncoding error:NULL];
    if(ok)ok=[fm moveItemAtURL:tmp toURL:entry error:NULL];
    if(!ok)[fm removeItemAtURL:tmp error:NULL];
    return ok;
}
BOOL RKInstallExample(NSURL *projects, NSURL *fixtures, NSString **diagnostic) {
    NSFileManager *fm=NSFileManager.defaultManager;
    if(diagnostic)*diagnostic=nil;
    if(!projects||![fm createDirectoryAtURL:projects withIntermediateDirectories:YES attributes:nil error:NULL]){
        if(diagnostic)*diagnostic=@"Cannot create Projects folder.";return NO;
    }
    struct stat st;
    if(lstat(projects.path.fileSystemRepresentation,&st)!=0||!S_ISDIR(st.st_mode)){
        if(diagnostic)*diagnostic=@"Projects must be a real directory, not a link.";return NO;
    }
    // Never overwrite an existing example, including a partially edited project.
    NSURL *example=[projects URLByAppendingPathComponent:@"Example" isDirectory:YES];
    if([fm fileExistsAtPath:example.path])return YES;
    NSURL *staging=[projects URLByAppendingPathComponent:[@".example-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    BOOL ok=[fm createDirectoryAtURL:staging withIntermediateDirectories:NO attributes:nil error:NULL];
    for(NSString *name in @[@"main.m",@"bridge.mm",@"helper.c",@"math.cpp",@"recompkit.json",@"factor.h"]){
        if(!ok)break;
        ok=[fm copyItemAtURL:[fixtures URLByAppendingPathComponent:name] toURL:[staging URLByAppendingPathComponent:name] error:NULL];
    }
    if(ok)ok=[fm moveItemAtURL:staging toURL:example error:NULL];
    if(!ok){[fm removeItemAtURL:staging error:NULL];if(diagnostic)*diagnostic=@"Cannot create Example project.";}
    return ok;
}
