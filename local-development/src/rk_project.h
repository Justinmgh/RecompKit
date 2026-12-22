#pragma once
#import <Foundation/Foundation.h>

// Manifest v1 is declarative. No raw arguments, commands, plugins or scripts.
NSDictionary *RKLoadProjectManifest(NSURL *root, NSString **diagnostic);
NSDictionary *RKValidateProjectManifestData(NSURL *root, NSData *data, NSString **diagnostic);
NSURL *RKProjectChild(NSURL *root, NSString *relative, BOOL directory);
NSString *RKSourceLanguage(NSString *source);
NSString *RKPreprocessedLanguage(NSString *language);
NSString *RKFileSHA256(NSURL *url);
NSString *RKCacheKey(NSArray<NSString *> *parts);
// Cache entries are committed by a same-volume directory rename, only after
// the object and its SHA-256 are both complete. Missing/corrupt entries miss.
BOOL RKRestoreObject(NSURL *cache, NSString *key, NSURL *destination);
BOOL RKStoreObject(NSURL *cache, NSString *key, NSURL *object);
// Same operation with an explicit object-data budget, for small capacity tests.
BOOL RKStoreObjectWithBudget(NSURL *cache, NSString *key, NSURL *object, unsigned long long budget);
NSURL *RKObjectCacheURL(void);
// Serial startup recovery: create a real cache directory and clean orphaned staging directories.
BOOL RKPrepareObjectCache(NSURL *cache, NSUInteger *removed);
NSDictionary *RKObjectCacheStats(NSURL *cache);
BOOL RKClearObjectCache(NSURL *cache);
BOOL RKStoreObjectEvictingWithBudget(NSURL *cache, NSString *key, NSURL *object, unsigned long long budget);
// A single serial build owns one index; no concurrent writers or external edits.
@interface RKObjectCacheSession : NSObject
+ (instancetype)openCache:(NSURL *)cache budget:(unsigned long long)budget evict:(BOOL)evict recoverPending:(BOOL)recover removed:(NSUInteger *)removed;
- (BOOL)restoreKey:(NSString *)key to:(NSURL *)destination;
- (BOOL)storeKey:(NSString *)key object:(NSURL *)object;
- (NSDictionary *)stats;
@end
BOOL RKInstallBundledProject(NSURL *projects, NSURL *fixtures, NSString *folder, NSString **diagnostic);
BOOL RKInstallExample(NSURL *projects, NSURL *fixtures, NSString **diagnostic);

// Manual retention for completed UUID-named runs only. Unknown/interrupted
// reports, linked roots and protected results are never selected.
NSArray<NSString *> *RKOldBuildFolders(NSURL *builds, NSUInteger keep, NSString *protectedName);
BOOL RKDeleteFinishedBuildFolder(NSURL *builds, NSString *name);

// Validates prebuilt iOS frameworks listed by project-relative <Name>.framework paths: flat layout,
// thin arm64 iOS MH_DYLIB (minos <= 16.0), install name @rpath/<Name>.framework/<Name>, Info.plist
// executable/package type, and dependencies limited to system paths or other embedded frameworks.
// Returns nil on success, otherwise an actionable diagnostic. `details` maps name to metadata.
NSString *RKValidateEmbeddedFrameworks(NSURL *root, NSArray<NSString *> *relative, NSDictionary **details);
