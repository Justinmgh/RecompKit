#pragma once
#import <Foundation/Foundation.h>

// Only inspect direct children of the app's Documents folder, without copying
// the SDK or enumerating its potentially very large directory tree.
static inline NSURL *RKLocalSDKURL(NSURL *documents) {
    if (!documents) return nil;
    NSFileManager *fm=NSFileManager.defaultManager;
    for (NSString *name in @[@"SDK",@"iPhoneOS-SDK",@"iPhoneOS.sdk"]) {
        NSURL *candidate=[documents URLByAppendingPathComponent:name isDirectory:YES];
        BOOL directory=NO;
        if ([fm fileExistsAtPath:candidate.path isDirectory:&directory] && directory) return candidate;
    }
    return nil;
}

// Check the SDK shape, not its authenticity or complete compiler compatibility.
static inline NSString *RKSDKVersion(NSURL *sdk, NSString **diagnostic) {
    if (diagnostic) *diagnostic=nil;
    NSFileManager *fm=NSFileManager.defaultManager;
    BOOL directory=NO;
    if (!sdk || ![fm fileExistsAtPath:sdk.path isDirectory:&directory] || !directory) {
        if (diagnostic) *diagnostic=@"SDK directory is missing or inaccessible.";
        return nil;
    }
    NSError *error=nil;
    NSURL *settingsURL=[sdk URLByAppendingPathComponent:@"SDKSettings.json"];
    NSData *data=[NSData dataWithContentsOfURL:settingsURL options:0 error:&error];
    if (!data) {
        if (diagnostic) *diagnostic=[NSString stringWithFormat:@"Cannot read SDKSettings.json: %@",error.localizedDescription?:@"unknown error"];
        return nil;
    }
    id settings=[NSJSONSerialization JSONObjectWithData:data options:0 error:&error];
    id version=[settings isKindOfClass:NSDictionary.class]?settings[@"Version"]:nil;
    NSRegularExpression *regex=[NSRegularExpression regularExpressionWithPattern:@"^[0-9]+(\\.[0-9]+){1,2}$" options:0 error:NULL];
    if (![version isKindOfClass:NSString.class] ||
        [regex numberOfMatchesInString:version options:0 range:NSMakeRange(0,[version length])]!=1 ||
        [version integerValue]<16) {
        if (diagnostic) *diagnostic=@"Invalid or unsupported SDKSettings.json Version (iPhoneOS 16.0 or later required).";
        return nil;
    }
    NSString *path=[[sdk URLByAppendingPathComponent:@"System/Library/Frameworks/UIKit.framework/UIKit.tbd"] path];
    directory=NO;
    if (![fm fileExistsAtPath:path isDirectory:&directory] || directory || ![fm isReadableFileAtPath:path]) {
        if (diagnostic) *diagnostic=@"Missing or unreadable System/Library/Frameworks/UIKit.framework/UIKit.tbd. Check that the entire SDK was transferred, including its links.";
        return nil;
    }
    return version;
}
