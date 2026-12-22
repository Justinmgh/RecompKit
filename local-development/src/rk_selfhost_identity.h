#pragma once
#include <stdio.h>
#include <string.h>

// Build 18 is the last one-time app-container transition. All later
// versions share this app identity; source folders still use build numbers.
#define RK_STABLE_SELFHOST_BUILD 18u
#define RK_STABLE_SELFHOST_NAME "RecompKit18"
#define RK_STABLE_SELFHOST_BUNDLE "dev.recompkit.selfhost18"

static inline unsigned RKSelfHostBuildNumber(const char *build){
    if(!build||*build<'1'||*build>'9')return 0;
    unsigned n=0, len=0;
    for(const char *p=build;*p;p++){
        if(++len>9||*p<'0'||*p>'9')return 0;
        n=n*10u+(unsigned)(*p-'0');
    }
    return n;
}
static inline int RKSelfHostIdentity(const char *build,const char *name,const char *bundle){
    unsigned n=RKSelfHostBuildNumber(build);
    if(!n||!name||!bundle)return 0;
    if(n>=RK_STABLE_SELFHOST_BUILD)
        return !strcmp(name,RK_STABLE_SELFHOST_NAME)&&!strcmp(bundle,RK_STABLE_SELFHOST_BUNDLE);
    char expectedName[32],expectedBundle[64];
    snprintf(expectedName,sizeof(expectedName),"RecompKit%u",n);
    snprintf(expectedBundle,sizeof(expectedBundle),"dev.recompkit.selfhost%u",n);
    return !strcmp(name,expectedName)&&!strcmp(bundle,expectedBundle);
}
#ifdef __OBJC__
static inline BOOL RKSelfHostManifestIdentity(NSDictionary *d){
    if(![d isKindOfClass:NSDictionary.class])return NO;
    id build=d[@"build"],name=d[@"name"],bundle=d[@"bundle_id"];
    if(![build isKindOfClass:NSString.class]||![name isKindOfClass:NSString.class]||![bundle isKindOfClass:NSString.class])return NO;
    // Reject embedded NUL or non-ASCII; C string comparison must be exact.
    for(NSString *value in @[build,name,bundle]){
        const char *utf8=value.UTF8String;
        if(value.length>64||![value canBeConvertedToEncoding:NSASCIIStringEncoding]||
           !utf8||strlen(utf8)!=value.length)return NO;
    }
    return RKSelfHostIdentity([build UTF8String],[name UTF8String],[bundle UTF8String])!=0;
}
#endif
