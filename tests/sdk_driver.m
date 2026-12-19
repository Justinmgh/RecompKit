#import "rk_sdk.h"
#include <stdio.h>
#include <stdlib.h>

static void check(BOOL condition, const char *description) {
    if (!condition) {fprintf(stderr,"FAIL: %s\n",description);exit(1);}
}
static void writeText(NSURL *url, NSString *text) {
    NSError *error=nil;
    check([text writeToURL:url atomically:YES encoding:NSUTF8StringEncoding error:&error],error.localizedDescription.UTF8String?:"write fixture");
}
int main(void) {
    @autoreleasepool {
        NSFileManager *fm=NSFileManager.defaultManager;
        NSURL *root=[fm.temporaryDirectory URLByAppendingPathComponent:NSUUID.UUID.UUIDString isDirectory:YES];
        check([fm createDirectoryAtURL:root withIntermediateDirectories:YES attributes:nil error:NULL],"create temp directory");
        @try {
            check(RKLocalSDKURL(root)==nil,"missing SDK");
            NSURL *alias=[root URLByAppendingPathComponent:@"iPhoneOS.sdk" isDirectory:YES];
            check([fm createDirectoryAtURL:alias withIntermediateDirectories:YES attributes:nil error:NULL],"create alias");
            check([RKLocalSDKURL(root).path isEqualToString:alias.path],"recognize .sdk alias");
            NSURL *file=[root URLByAppendingPathComponent:@"SDK" isDirectory:NO];
            writeText(file,@"not a directory");
            check([RKLocalSDKURL(root).path isEqualToString:alias.path],"skip regular file at canonical name");
            check([fm removeItemAtURL:file error:NULL],"remove masking file");
            NSURL *sdk=[root URLByAppendingPathComponent:@"SDK" isDirectory:YES];
            check([fm createDirectoryAtURL:sdk withIntermediateDirectories:YES attributes:nil error:NULL],"create canonical SDK");
            check([RKLocalSDKURL(root).path isEqualToString:sdk.path],"prefer canonical name");
            NSString *diagnostic=nil;
            check(!RKSDKVersion(sdk,&diagnostic)&&diagnostic.length>0,"missing settings");
            NSURL *settings=[sdk URLByAppendingPathComponent:@"SDKSettings.json"];
            writeText(settings,@"{\"Version\":18}");
            check(!RKSDKVersion(sdk,&diagnostic)&&diagnostic.length>0,"invalid version type");
            writeText(settings,@"{\"Version\":\"15.0\"}");
            check(!RKSDKVersion(sdk,&diagnostic)&&diagnostic.length>0,"old SDK");
            writeText(settings,@"{\"Version\":\"18.2\"}");
            check(!RKSDKVersion(sdk,&diagnostic)&&diagnostic.length>0,"missing UIKit");
            NSURL *stub=[sdk URLByAppendingPathComponent:@"System/Library/Frameworks/UIKit.framework/UIKit.tbd"];
            check([fm createDirectoryAtURL:stub withIntermediateDirectories:YES attributes:nil error:NULL],"create invalid stub directory");
            check(!RKSDKVersion(sdk,&diagnostic)&&diagnostic.length>0,"reject stub directory");
            check([fm removeItemAtURL:stub error:NULL],"remove stub directory");
            writeText(stub,@"test stub");
            check([RKSDKVersion(sdk,&diagnostic) isEqualToString:@"18.2"]&&!diagnostic,"valid SDK shape");
            check(!RKSDKVersion(stub,&diagnostic)&&diagnostic.length>0,"reject regular file as SDK");
            puts("SDK import regression checks passed");
        } @finally {[fm removeItemAtURL:root error:NULL];}
    }
    return 0;
}
