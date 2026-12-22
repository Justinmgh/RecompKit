#import <UIKit/UIKit.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>
#include "ioscc.h"
#include "rk_zip.h"
#include "rk_resources.h"
#include "rk_framework.h"
#include "rk_macho.h"
#include "rk_archive.h"
#include "rk_archive_write.h"
#import "rk_metrics.h"
#import "rk_project_list.h"
#import "rk_sdk.h"
#import "rk_project.h"
#include "rk_worker_policy.h"
#include "rk_perf_policy.h"
#include "rk_compare.h"
#include "rk_benchmark.h"
#include "rk_selfhost_identity.h"
#import <CommonCrypto/CommonDigest.h>
#include <pthread.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <errno.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdint.h>
#include <stdatomic.h>
#include <stdbool.h>

// The only cross-thread control; never interrupt Clang or LLD mid-invocation.
static atomic_bool RKStopRequested;
// Defensive gate: the upstream compiler/linker remains strictly serial.
static pthread_mutex_t RKCompilerGate=PTHREAD_MUTEX_INITIALIZER;

static int invoke(NSArray<NSString *> *args, BOOL link) {
    size_t n=args.count;
    const char **argv=calloc(n+1,sizeof(char*));
    if(!argv)return 126;
    for(NSUInteger i=0;i<n;i++)argv[i]=[args[i] UTF8String];
    if(pthread_mutex_lock(&RKCompilerGate)!=0){free(argv);return 126;}
    int status=126;
    @try { status=link?ioscc_ld((int)n,argv):ioscc_cc((int)n,argv); }
    @finally { pthread_mutex_unlock(&RKCompilerGate);free(argv); }
    return status;
}
static NSString *digest(NSString *path) {
    FILE *f=fopen(path.fileSystemRepresentation,"rb");if(!f)return nil;
    CC_SHA256_CTX c; CC_SHA256_Init(&c);
    unsigned char buf[65536],md[CC_SHA256_DIGEST_LENGTH];size_t n;
    while((n=fread(buf,1,sizeof(buf),f)))CC_SHA256_Update(&c,buf,(CC_LONG)n);
    BOOL error=ferror(f)!=0;fclose(f);if(error)return nil;
    CC_SHA256_Final(md,&c);NSMutableString *hex=[NSMutableString string];
    for(size_t i=0;i<sizeof(md);i++)[hex appendFormat:@"%02x",md[i]];
    return hex;
}
// Only preview a bounded tail in UI; the complete log remains on disk.
static NSString *RKLogTail(NSURL *url){
    if(!url.isFileURL)return @"";
    int fd=open(url.fileSystemRepresentation,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0)return @"";
    struct stat st;unsigned char bytes[48*1024];size_t used=0;
    if(fstat(fd,&st)==0&&S_ISREG(st.st_mode)&&st.st_size>0){
        size_t want=(size_t)MIN((off_t)sizeof(bytes),st.st_size);
        off_t start=st.st_size-(off_t)want;
        while(used<want){
            ssize_t n=pread(fd,bytes+used,want-used,start+(off_t)used);
            if(n<0&&errno==EINTR)continue;
            if(n<=0)break;used+=(size_t)n;
        }
    }
    close(fd);
    size_t skip=0;while(skip<used&&skip<3&&(bytes[skip]&0xc0)==0x80)skip++;
    NSString *tail=[[NSString alloc] initWithBytes:bytes+skip length:used-skip encoding:NSUTF8StringEncoding];
    if(!tail)tail=[[NSString alloc] initWithBytes:bytes length:used encoding:NSISOLatin1StringEncoding];
    if(tail.length>12000)tail=[tail substringFromIndex:tail.length-12000];
    return tail?:@"";
}
// A compact append-only journal preserves each stage boundary. Full JSON
// snapshots are bounded to periodic checkpoints and the final outcome.
static BOOL saveReport(NSMutableDictionary *report,NSURL *url){
    NSTimeInterval start=NSProcessInfo.processInfo.systemUptime;
    report[@"report_snapshot_writes"]=@([report[@"report_snapshot_writes"] unsignedIntegerValue]+1);
    NSData *d=[NSJSONSerialization dataWithJSONObject:report options:NSJSONWritingPrettyPrinted|NSJSONWritingSortedKeys error:nil];
    BOOL ok=d&&[d writeToURL:url options:NSDataWritingAtomic error:nil];
    report[@"report_snapshot_seconds"]=@([report[@"report_snapshot_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-start);
    return ok;
}
static BOOL journalStage(NSMutableDictionary *report,NSURL *url,NSDictionary *step,NSString *event){
    NSMutableDictionary *counters=[NSMutableDictionary dictionary];
    for(NSString *key in @[@"cache_hits",@"cache_misses",@"cache_writes",@"cache_store_failures",@"completed_translation_units",@"archive_cache_hits",@"archive_cache_misses",@"archive_cache_writes",@"archive_cache_store_failures",@"archive_cache_bypasses"]){
        if(report[key])counters[key]=report[key];
    }
    NSDictionary *record=@{@"event":event,@"step_index":@([report[@"steps"] count]-1),@"step":step,@"counters":counters};
    NSData *data=[NSJSONSerialization dataWithJSONObject:record options:0 error:NULL];
    if(!data)return NO;
    NSMutableData *line=[data mutableCopy];[line appendBytes:"\n" length:1];
    NSURL *journal=[[url URLByDeletingLastPathComponent] URLByAppendingPathComponent:@"stages.ndjson"];
    NSTimeInterval start=NSProcessInfo.processInfo.systemUptime;
    FILE *f=fopen(journal.fileSystemRepresentation,"ab");
    if(!f)return NO;
    BOOL ok=fwrite(line.bytes,1,line.length,f)==line.length;
    if(fclose(f)!=0)ok=NO;
    if(ok){
        report[@"journal_records"]=@([report[@"journal_records"] unsignedIntegerValue]+1);
        report[@"journal_bytes"]=@([report[@"journal_bytes"] unsignedLongLongValue]+line.length);
        report[@"journal_write_seconds"]=@([report[@"journal_write_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-start);
    }
    return ok;
}
// Tiny disposable cache exercises the same eviction and clear APIs on-device.
static int RKCachePolicyTest(NSURL *root,NSMutableDictionary *report){
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *scratch=[root URLByAppendingPathComponent:@"cache-policy-test" isDirectory:YES];
    NSURL *cache=[scratch URLByAppendingPathComponent:@"objects" isDirectory:YES];
    if(![fm createDirectoryAtURL:scratch withIntermediateDirectories:NO attributes:nil error:NULL])return 10;
    @try {
        NSURL *object=[scratch URLByAppendingPathComponent:@"fixture.o"];
        if(![@"1234" writeToURL:object atomically:YES encoding:NSUTF8StringEncoding error:NULL])return 10;
        NSString *a=RKCacheKey(@[@"first"]),*b=RKCacheKey(@[@"second"]),*c=RKCacheKey(@[@"third"]);
        if(!a||!b||!c||!RKStoreObjectEvictingWithBudget(cache,a,object,8)||!RKStoreObjectEvictingWithBudget(cache,b,object,8))return 10;
        if(![fm setAttributes:@{NSFileModificationDate:[NSDate dateWithTimeIntervalSince1970:10]} ofItemAtPath:[cache URLByAppendingPathComponent:a].path error:NULL]||
           ![fm setAttributes:@{NSFileModificationDate:[NSDate dateWithTimeIntervalSince1970:20]} ofItemAtPath:[cache URLByAppendingPathComponent:b].path error:NULL])return 10;
        RKObjectCacheSession *session=[RKObjectCacheSession openCache:cache budget:8 evict:YES recoverPending:YES removed:NULL];
        if(![session restoreKey:a to:[scratch URLByAppendingPathComponent:@"touch.o"]]||
           ![session storeKey:c object:object])return 10;
        if([session restoreKey:b to:[scratch URLByAppendingPathComponent:@"evicted.o"]]||
           ![session restoreKey:a to:[scratch URLByAppendingPathComponent:@"retained.o"]])return 10;
        NSDictionary *indexed=[session stats],*disk=RKObjectCacheStats(cache);
        if([indexed[@"directory_scans"] unsignedIntegerValue]!=1||[indexed[@"evictions"] unsignedIntegerValue]!=1||
           [indexed[@"bytes"] unsignedLongLongValue]!=8||![indexed[@"bytes"] isEqual:disk[@"bytes"]]||
           ![indexed[@"entries"] isEqual:disk[@"entries"]])return 10;
        if(!RKClearObjectCache(cache))return 10;
        NSDictionary *cleared=RKObjectCacheStats(cache);
        if(![cleared[@"available"] boolValue]||[cleared[@"entries"] unsignedIntegerValue]||
           ![fm fileExistsAtPath:object.path])return 10;
        report[@"cache_policy_test"]=@{@"budget_bytes":@8,@"evicted_untouched":@YES,@"kept_recent_hit":@YES,@"clear_passed":@YES,@"production_cache_unchanged":@YES,@"index_directory_scans":@1,@"index_matches_disk":@YES};
        return 0;
    } @finally {[fm removeItemAtURL:scratch error:NULL];}
}
static int stage(NSString *name, NSMutableDictionary *report, NSURL *url,int (^work)(void)){
    if(atomic_load(&RKStopRequested)){
        report[@"stop_reason"]=@"user_requested";saveReport(report,url);return 125;
    }
    NSMutableArray *steps=report[@"steps"];
    NSMutableDictionary *step=[@{@"name":name,@"status":@"running"} mutableCopy];
    [steps addObject:step];if(!journalStage(report,url,step,@"start"))return 126;
    fprintf(stderr,"\n== %s ==\n",name.UTF8String);fflush(stderr);
    BOOL unit=[name hasPrefix:@"Preprocess: "]||[name hasPrefix:@"Object: "];
    BOOL detailed=[report[@"detailed_stage_metrics"] boolValue];
    NSTimeInterval now=NSProcessInfo.processInfo.systemUptime;
    if(RKNotifyStage(unit,report[@"last_progress_uptime"]!=nil,now,[report[@"last_progress_uptime"] doubleValue])){
        [[NSNotificationCenter defaultCenter] postNotificationName:@"RKBuildStage" object:nil userInfo:@{@"name":name}];
        report[@"last_progress_uptime"]=@(now);
        report[@"progress_notifications"]=@([report[@"progress_notifications"] unsignedIntegerValue]+1);
    }
    BOOL sample=RKSampleStage(steps.count,unit,detailed);
    NSTimeInterval telemetryStart=NSProcessInfo.processInfo.systemUptime;
    NSDictionary *before=sample?RKSampleProcess():nil;
    if(before){RKRecordMemorySample(report,before);}
    report[@"stage_telemetry_seconds"]=@([report[@"stage_telemetry_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-telemetryStart);
    NSTimeInterval start=NSProcessInfo.processInfo.systemUptime;
    int rc=work();
    step[@"seconds"]=@(NSProcessInfo.processInfo.systemUptime-start);
    telemetryStart=NSProcessInfo.processInfo.systemUptime;
    if(sample||rc){
    report[@"stage_samples"]=@([report[@"stage_samples"] unsignedIntegerValue]+1);
    NSMutableDictionary *after=[RKSampleProcess() mutableCopy];RKRecordMemorySample(report,after);
    NSProcessInfo *pi=NSProcessInfo.processInfo;
    after[@"thermal_state"]=@(pi.thermalState);
    after[@"low_power_mode"]=@(pi.lowPowerModeEnabled);
#if TARGET_OS_IOS
    uint64_t headroom=os_proc_available_memory();
    after[@"available_memory_bytes"]=@(headroom);
    // Capacity samples are only advisory. No additional compiler calls.
    unsigned hint=RKAdvisoryWorkerLimit(headroom,pi.physicalMemory,
        (unsigned)pi.activeProcessorCount,pi.lowPowerModeEnabled||pi.thermalState>=NSProcessInfoThermalStateFair);
    after[@"advisory_worker_limit"]=@(hint);
    NSMutableDictionary *hist=report[@"worker_capacity_samples"];
    if(!hist){hist=[NSMutableDictionary dictionary];report[@"worker_capacity_samples"]=hist;}
    NSString *bucket=[NSString stringWithFormat:@"%u",hint];
    hist[bucket]=@([hist[bucket] unsignedIntegerValue]+1);
    if(!report[@"minimum_advisory_worker_limit"]||hint<[report[@"minimum_advisory_worker_limit"] unsignedIntValue])
        report[@"minimum_advisory_worker_limit"]=@(hint);
    if(!report[@"maximum_advisory_worker_limit"]||hint>[report[@"maximum_advisory_worker_limit"] unsignedIntValue])
        report[@"maximum_advisory_worker_limit"]=@(hint);
    if(!report[@"minimum_sample_available_memory_bytes"]||
        headroom<[report[@"minimum_sample_available_memory_bytes"] unsignedLongLongValue])
        report[@"minimum_sample_available_memory_bytes"]=@(headroom);
#endif
    if(!report[@"maximum_sample_thermal_state"]||
       pi.thermalState>[report[@"maximum_sample_thermal_state"] integerValue])
        report[@"maximum_sample_thermal_state"]=@(pi.thermalState);
    step[@"process_after"]=after;
    if(before){NSNumber *cpu=RKCPUSeconds(before,after);if(cpu)step[@"cpu_seconds"]=cpu;}
    }
    report[@"stage_telemetry_seconds"]=@([report[@"stage_telemetry_seconds"] doubleValue]+NSProcessInfo.processInfo.systemUptime-telemetryStart);
    step[@"exit_code"]=@(rc);step[@"status"]=rc?@"failed":@"passed";
    fprintf(stderr,"exit=%d (%.3fs)\n",rc,[step[@"seconds"] doubleValue]);fflush(stderr);
    if(!journalStage(report,url,step,@"finish"))return 126;
    if((rc||steps.count%64==0)&&!saveReport(report,url))return 126;
    return rc;
}
#include "rk_project_build.h"
#include "rk_update.h"
#include "rk_zip_import.h"
#include "rk_workspace.h"
@interface RKController : UIViewController <UIDocumentPickerDelegate>
@property(nonatomic,strong) UIButton *selectButton,*localSDKButton,*buildButton,*projectButton,*exportButton,*diagnosticsButton,*stopButton,*importButton,*localImportButton;
@property(nonatomic) NSUInteger pickerMode;
@property(nonatomic,strong) UITextView *log;
@property(nonatomic,strong) UILabel *statusLabel;
@property(nonatomic,strong) NSURL *selectedSDK,*ipa,*lastReport,*lastLog,*projectRoot;
@property(nonatomic,strong) NSString *sdkVersion;
@property(nonatomic) BOOL busy,sdkIsLocal;
@property(nonatomic) NSUInteger checkpointLimit;
@property(nonatomic,strong) NSString *benchmarkID;
@property(nonatomic,strong) NSArray *benchmarkRows;
@end
@implementation RKController
- (UIButton *)button:(NSString *)title action:(SEL)action {
    UIButton *b=[UIButton buttonWithType:UIButtonTypeSystem];
    [b setTitle:title forState:UIControlStateNormal];
    b.titleLabel.font=[UIFont preferredFontForTextStyle:UIFontTextStyleHeadline];
    [b addTarget:self action:action forControlEvents:UIControlEventTouchUpInside];
    return b;
}
- (void)viewDidLoad {
    [super viewDidLoad];self.view.backgroundColor=UIColor.systemBackgroundColor;
    self.title=[NSString stringWithFormat:@"RecompKit • build %@",[NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleVersion"]?:@"?"];
    self.localSDKButton=[self button:@"1. Load SDK from RecompKit folder" action:@selector(loadLocalSDK)];
    self.selectButton=[self button:@"Browse SDK folder (optional)" action:@selector(pick)];
    self.projectButton=[self button:@"2. Projects" action:@selector(pickProject)];
    self.importButton=[self button:@"Import ZIP (project / update)" action:@selector(pickImport)];
    self.localImportButton=[self button:@"Import from local Imports folder" action:@selector(pickLocalImport)];
    self.navigationItem.leftBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"Build history" style:UIBarButtonItemStylePlain target:self action:@selector(showBuildHistory)];
    self.navigationItem.rightBarButtonItem=[[UIBarButtonItem alloc] initWithTitle:@"Storage" style:UIBarButtonItemStylePlain target:self action:@selector(showCache)];
    self.statusLabel=[UILabel new];self.statusLabel.text=@"Load an SDK to build.";self.statusLabel.textColor=UIColor.secondaryLabelColor;self.statusLabel.numberOfLines=2;
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(stageChanged:) name:@"RKBuildStage" object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(benchmarkResign:) name:UIApplicationWillResignActiveNotification object:nil];
    [[NSNotificationCenter defaultCenter] addObserver:self selector:@selector(appBecameActive:) name:UIApplicationDidBecomeActiveNotification object:nil];
    self.buildButton=[self button:@"Run compiler self-test" action:@selector(start)];
    self.exportButton=[self button:@"Export build output" action:@selector(exportIPA)];
    self.stopButton=[self button:@"Stop after current stage" action:@selector(requestStop)];self.stopButton.hidden=YES;
    self.diagnosticsButton=[self button:@"Export diagnostics" action:@selector(exportDiagnostics)];
    self.buildButton.enabled=NO;self.projectButton.enabled=YES;self.exportButton.enabled=NO;self.diagnosticsButton.enabled=NO;
    self.log=[UITextView new];self.log.editable=NO;self.log.font=[UIFont monospacedSystemFontOfSize:13 weight:UIFontWeightRegular];
    self.log.text=@"Keep your authorized iPhoneOS SDK in this RecompKit app folder. It is detected automatically when the app launches. Projects and Imports stay in Documents. From Build 18 onward, install future updates over the existing app using the same bundle ID and signing identity; do not uninstall. Back up your data first.\n";
    UIStackView *stack=[[UIStackView alloc] initWithArrangedSubviews:@[self.localSDKButton,self.selectButton,self.importButton,self.localImportButton,self.projectButton,self.buildButton,self.stopButton,self.exportButton,self.diagnosticsButton,self.statusLabel,self.log]];
    stack.axis=UILayoutConstraintAxisVertical;stack.spacing=12;stack.translatesAutoresizingMaskIntoConstraints=NO;
    [self.view addSubview:stack];UILayoutGuide *g=self.view.safeAreaLayoutGuide;
    [NSLayoutConstraint activateConstraints:@[[stack.topAnchor constraintEqualToAnchor:g.topAnchor constant:20],[stack.bottomAnchor constraintEqualToAnchor:g.bottomAnchor constant:-20],[stack.leadingAnchor constraintEqualToAnchor:g.leadingAnchor constant:24],[stack.trailingAnchor constraintEqualToAnchor:g.trailingAnchor constant:-24]]];
    // Make the shared Documents folder discoverable even on a fresh install.
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    if(documents){
        NSURL *imports=[documents URLByAppendingPathComponent:@"Imports" isDirectory:YES];
        if(RKImportAbsent(imports))
            [NSFileManager.defaultManager createDirectoryAtURL:imports withIntermediateDirectories:NO attributes:nil error:NULL];
    }
    if(documents){
        NSURL *instructions=[documents URLByAppendingPathComponent:@"SDK-IMPORT.txt"];
        if(![NSFileManager.defaultManager fileExistsAtPath:instructions.path]){
            NSError *error=nil;
            if(![@"Place the entire authorized iPhoneOS SDK folder here, named SDK. SDKSettings.json must be directly inside SDK. Then tap Load SDK from RecompKit folder in the app.\n" writeToURL:instructions atomically:YES encoding:NSUTF8StringEncoding error:&error]){
                [self append:[NSString stringWithFormat:@"Cannot create SDK import instructions: %@",error.localizedDescription?:@"unknown error"]];
            }
        }
        NSString *exampleError=nil;
        NSURL *projects=[documents URLByAppendingPathComponent:@"Projects" isDirectory:YES];
        NSURL *fixtures=[NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:@"project-example" isDirectory:YES];
        if(!RKInstallExample(projects,fixtures,&exampleError))[self append:exampleError?:@"Cannot prepare Example project."];
        NSDictionary *bundled=@{@"LibraryExample":@"project-library",@"LargeExample":@"project-large",@"ArchiveExample":@"project-archive",@"SourceLibraryExample":@"project-source-library",@"ScaleExample":@"project-scale",@"StressExample":@"project-stress",@"TargetSettingsExample":@"project-target-settings",@"ResourceExample":@"project-resources",@"FrameworkExample":@"project-framework",@"ResumeExample":@"project-resume"};
        for(NSString *folder in bundled){
            NSString *resource=bundled[folder];
            NSURL *bundledURL=[NSBundle.mainBundle.resourceURL URLByAppendingPathComponent:resource isDirectory:YES];
            // Self-hosted minimal bundles do not include every optional sample.
            if(![NSFileManager.defaultManager fileExistsAtPath:bundledURL.path])continue;
            if(!RKInstallBundledProject(projects,bundledURL,folder,&exampleError))
                [self append:exampleError?:@"Cannot prepare sample project."];
        }
        // Only local, previously user-provided SDK; no download or build.
        [self autoLoadLocalSDK];
        [self append:[self workspaceSummary]];
    }
}
- (void)benchmarkResign:(NSNotification *)note {
    (void)note; if(self.benchmarkID&&self.busy)[self requestStop];
}
- (void)appBecameActive:(NSNotification *)note {
    (void)note;
    dispatch_async(dispatch_get_main_queue(),^{if(!self.busy&&!self.selectedSDK)[self autoLoadLocalSDK];});
}
- (void)autoLoadLocalSDK {
    if(self.busy||self.selectedSDK)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *sdk=RKLocalSDKURL(documents);
    if(sdk){
        [self append:@"Automatically loading the local SDK…"];
        [self acceptSDK:sdk local:YES];
    }else [self append:@"No local SDK found. Copy it once to this app folder, then tap Load SDK."];
}
// Read-only inventory of direct project folders. Do not expose the private
// sandbox UUID or claim that an installation retained data just from its ID.
- (NSString *)workspaceSummary {
    NSString *actual=NSBundle.mainBundle.bundleIdentifier?:@"unknown";
    NSString *expected=[NSString stringWithUTF8String:RK_STABLE_SELFHOST_BUNDLE];
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *root=RKProjectChild(documents,@"Projects",YES);
    NSArray *items=root?[NSFileManager.defaultManager contentsOfDirectoryAtURL:root includingPropertiesForKeys:nil options:0 error:NULL]:nil;
    NSMutableArray *names=[NSMutableArray array];
    NSUInteger count=0;
    for(NSURL *item in items){
        if(!RKImportRealDirectory(item))continue;
        if(!RKProjectChild(item,@"recompkit.json",NO))continue;
        count++;
        if(names.count<12){
            NSString *folder=item.lastPathComponent;
            if(folder.length<=80&&[folder rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].location==NSNotFound)[names addObject:folder];
        }
    }
    [names sortUsingSelector:@selector(compare:)];
    NSString *listing=items?(count?[names componentsJoinedByString:@", "]:@"none"):@"unavailable";
    if(count>names.count)listing=[listing stringByAppendingFormat:@" (+%lu more)",(unsigned long)(count-names.count)];
    NSString *sdk=self.sdkVersion?(self.sdkIsLocal?[NSString stringWithFormat:@"%@ (local)",self.sdkVersion]:[NSString stringWithFormat:@"%@ (external)",self.sdkVersion]):@"not loaded";
    return [NSString stringWithFormat:@"Installed bundle ID: %@\nExpected: %@%@\nSDK: %@\nProjects (%lu): %@",
        actual,expected,[actual isEqualToString:expected]?@" (matches)":@" (different; inspect signer)",sdk,(unsigned long)count,listing];
}
- (void)append:(NSString *)line {self.log.text=[self.log.text stringByAppendingFormat:@"%@\n",line];[self.log scrollRangeToVisible:NSMakeRange(self.log.text.length,0)];}
- (void)acceptSDK:(NSURL *)url local:(BOOL)local {
    self.selectedSDK=nil;self.sdkVersion=nil;self.buildButton.enabled=NO;self.projectButton.enabled=YES;
    if (!url) {[self append:@"No SDK selected."];return;}
    [self append:[NSString stringWithFormat:@"Checking %@: %@",local?@"local SDK":@"selected SDK",url.lastPathComponent]];
    BOOL scoped=!local&&[url startAccessingSecurityScopedResource];
    NSString *diagnostic=nil;
    NSString *version=RKSDKVersion(url,&diagnostic);
    if(scoped)[url stopAccessingSecurityScopedResource];
    if(!version){[self append:diagnostic?:@"SDK validation failed."];return;}
    self.selectedSDK=url;self.sdkVersion=version;self.sdkIsLocal=local;
    self.buildButton.enabled=YES;self.projectButton.enabled=YES;self.statusLabel.text=@"Ready to build.";
    [self append:[NSString stringWithFormat:@"SDK selected: %@ (%@). Ready for offline build.",version,local?@"local Documents":@"document picker"]];
}
- (void)loadLocalSDK {
    if(self.busy)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *sdk=RKLocalSDKURL(documents);
    if(!sdk){
        self.selectedSDK=nil;self.sdkVersion=nil;self.buildButton.enabled=NO;self.projectButton.enabled=YES;
        [self append:@"SDK folder not found. In Files > On My iPad > RecompKit, place the complete SDK under the name SDK (also accepted: iPhoneOS-SDK, iPhoneOS.sdk). SDKSettings.json must be directly inside it."];
        return;
    }
    [self acceptSDK:sdk local:YES];
}
- (void)pick {
    if(self.busy)return;
    self.pickerMode=0;
    [self append:@"Opening system folder picker…"];
    UIDocumentPickerViewController *p=[[UIDocumentPickerViewController alloc] initForOpeningContentTypes:@[UTTypeDirectory] asCopy:NO];p.delegate=self;[self presentViewController:p animated:YES completion:nil];
}
- (void)pickImport {
    if(self.busy)return;
    self.pickerMode=1;
    UIDocumentPickerViewController *p=[[UIDocumentPickerViewController alloc] initForOpeningContentTypes:@[UTTypeZIP] asCopy:YES];
    p.delegate=self;[self presentViewController:p animated:YES completion:nil];
}
- (void)pickLocalImport {
    if(self.busy)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *inbox=RKProjectChild(documents,@"Imports",YES);
    NSArray *items=inbox?[NSFileManager.defaultManager contentsOfDirectoryAtURL:inbox includingPropertiesForKeys:nil options:0 error:NULL]:nil;
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Local Imports"
        message:@"Put an update ZIP or extracted project folder in Files > On My iPad > this RecompKit > Imports. Existing base projects are detected automatically."
        preferredStyle:UIAlertControllerStyleAlert];
    NSUInteger count=0;
    for(NSURL *item in items){
        if(count>=15)break;
        if(![item.pathExtension.lowercaseString isEqual:@"zip"]&&!RKProjectChild(item,@"recompkit.json",NO))continue;
        count++;
        [a addAction:[UIAlertAction actionWithTitle:item.lastPathComponent style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
            [self importZIPItem:item];
        }]];
    }
    [a addAction:[UIAlertAction actionWithTitle:@"Done" style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)importZIPItem:(NSURL *)source {
    if(self.busy||!source)return;
    self.pickerMode=0;self.busy=YES;self.importButton.enabled=NO;self.localImportButton.enabled=NO;
    self.statusLabel.text=@"Reading and verifying import…";
    [self append:@"Importing into a new folder. Existing projects stay unchanged."];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED,0),^{
        BOOL scoped=[source startAccessingSecurityScopedResource];
        NSString *name=nil,*problem=nil;
        @try {
            NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
            NSURL *projects=RKProjectChild(documents,@"Projects",YES);
            NSURL *inbox=RKProjectChild(documents,@"Imports",YES);
            name=RKImportZIPOrFolder(source,projects,inbox,&problem);
        } @catch(NSException *ex){problem=ex.reason?:@"Import failed.";}
        @finally {if(scoped)[source stopAccessingSecurityScopedResource];}
        dispatch_async(dispatch_get_main_queue(),^{
            self.busy=NO;self.importButton.enabled=YES;self.localImportButton.enabled=YES;
            self.statusLabel.text=name?(problem?@"Update already applied. Nothing changed.":@"Project imported. Choose Projects to build."):@"Import refused. Original unchanged.";
            [self append:problem?: (name?[NSString stringWithFormat:@"Ready: Projects/%@. Original preserved. No build was started.",name]:@"Import failed.")];
        });
    });
}
- (void)documentPicker:(UIDocumentPickerViewController *)controller didPickDocumentsAtURLs:(NSArray<NSURL *> *)urls {
    NSURL *url=urls.firstObject;
    if(!url){self.pickerMode=0;return;}
    if(self.pickerMode==0){[self append:@"SDK folder selected."];[self acceptSDK:url local:NO];return;}
    [self importZIPItem:url];
}
- (void)documentPickerWasCancelled:(UIDocumentPickerViewController *)controller {
    if(self.pickerMode)[self append:@"Import cancelled. No project changed."];
    else [self append:@"SDK folder picker cancelled."];
    self.pickerMode=0;
}
- (void)stageChanged:(NSNotification *)note {
    NSString *name=note.userInfo[@"name"];
    dispatch_async(dispatch_get_main_queue(),^{if(self.busy&&!atomic_load(&RKStopRequested))self.statusLabel.text=name;});
}
- (void)showCache {
    if(self.busy)return;
    NSURL *cache=RKObjectCacheURL();NSDictionary *stats=RKObjectCacheStats(cache);
    NSString *cacheMessage=[stats[@"available"] boolValue]?[NSString stringWithFormat:@"%@ of 512 MiB cached object/archive data • %@ entries. Clearing removes compiled objects, eligible archives and experimental preprocessing entries, not SDK or projects.",
        [NSByteCountFormatter stringFromByteCount:[stats[@"bytes"] longLongValue] countStyle:NSByteCountFormatterCountStyleFile],stats[@"entries"]]:@"Cache statistics unavailable.";
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *builds=RKProjectChild(documents,@"Builds",YES);
    NSString *protectedName=(self.lastReport?:self.ipa?:self.lastLog).URLByDeletingLastPathComponent.lastPathComponent;
    NSArray *old=RKOldBuildFolders(builds,3,protectedName);
    BOOL serialReads=[NSUserDefaults.standardUserDefaults boolForKey:@"RKSerialReadChecks"];
    NSString *readMode=serialReads?@"Serial (1 reader)":@"Automatic (up to 4 readers)";
    BOOL detailed=[NSUserDefaults.standardUserDefaults boolForKey:@"RKDetailedStageMetrics"];
    BOOL audit=[NSUserDefaults.standardUserDefaults boolForKey:@"RKPreprocessAudit"];
    BOOL closed=[NSUserDefaults.standardUserDefaults boolForKey:@"RKClosedPreprocess"];
    NSDictionary *closedDisk=RKObjectCacheStats(RKClosedCacheURL());
    NSString *message=[NSString stringWithFormat:@"%@\n\n%@\nRead checks: %@\nStage metrics: %@\nPreprocess audit (no skips): %@",[self workspaceSummary],cacheMessage,readMode,detailed?@"Detailed":@"Compact",audit?@"On":@"Off"];
    message=[message stringByAppendingFormat:@"\nClosed preprocess cache (experimental): %@ • %@ of 64 MiB",closed&&!audit?@"On":@"Off",
        [NSByteCountFormatter stringFromByteCount:[closedDisk[@"bytes"] longLongValue] countStyle:NSByteCountFormatterCountStyleFile]];
    if(old.count)message=[message stringByAppendingFormat:@"\n\n%lu older finished build folders can be deleted (outputs and diagnostics). Keeps the newest three finished runs, the current result and all interrupted runs. Export wanted builds first.",(unsigned long)old.count];
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Storage" message:message preferredStyle:UIAlertControllerStyleAlert];
    [a addAction:[UIAlertAction actionWithTitle:@"Done" style:UIAlertActionStyleCancel handler:nil]];
    __weak RKController *weakSelf=self;
    if(self.selectedSDK)[a addAction:[UIAlertAction actionWithTitle:@"Benchmark a project (8 builds)" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        [controller pickProjectForBenchmark:YES];
    }]];
    [a addAction:[UIAlertAction actionWithTitle:serialReads?@"Use automatic read checks":@"Use serial read checks"
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        [NSUserDefaults.standardUserDefaults setBool:!serialReads forKey:@"RKSerialReadChecks"];
        [controller append:serialReads?@"Independent read checks: automatic (up to 4).":@"Independent read checks: serial (1)."];
    }]];
    [a addAction:[UIAlertAction actionWithTitle:detailed?@"Use compact stage metrics":@"Use detailed stage metrics"
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        if(!weakSelf||weakSelf.busy)return;
        [NSUserDefaults.standardUserDefaults setBool:!detailed forKey:@"RKDetailedStageMetrics"];
    }]];
    [a addAction:[UIAlertAction actionWithTitle:audit?@"Disable preprocess audit":@"Enable preprocess audit"
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        if(!weakSelf||weakSelf.busy)return;
        [NSUserDefaults.standardUserDefaults setBool:!audit forKey:@"RKPreprocessAudit"];
        if(!audit)[NSUserDefaults.standardUserDefaults setBool:NO forKey:@"RKClosedPreprocess"];
    }]];
    [a addAction:[UIAlertAction actionWithTitle:closed?@"Disable closed preprocess cache":@"Enable closed preprocess cache"
        style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
        if(!weakSelf||weakSelf.busy)return;
        [NSUserDefaults.standardUserDefaults setBool:!closed forKey:@"RKClosedPreprocess"];
        if(!closed)[NSUserDefaults.standardUserDefaults setBool:NO forKey:@"RKPreprocessAudit"];
    }]];
    [a addAction:[UIAlertAction actionWithTitle:@"Clear compiled cache" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *action){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        BOOL ok=RKClearObjectCache(cache);
        BOOL ppOK=RKClearObjectCache(RKClosedCacheURL());
        ok=ok&&ppOK;
        [controller append:ok?@"Compiled object/archive cache cleared.":@"Could not clear all cache entries."];
    }]];
    if(old.count)[a addAction:[UIAlertAction actionWithTitle:@"Delete older finished builds" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *action){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        NSArray *eligible=RKOldBuildFolders(builds,3,protectedName);
        NSUInteger deleted=0;
        for(NSString *name in old)if([eligible containsObject:name]&&RKDeleteFinishedBuildFolder(builds,name))deleted++;
        [controller append:[NSString stringWithFormat:@"Deleted %lu of %lu selected old build folders. SDK, projects and compiler cache unchanged.",(unsigned long)deleted,(unsigned long)old.count]];
    }]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)pickProject {
    if(self.busy)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    RKWorkspaceList *list=[[RKWorkspaceList alloc] initWithStyle:UITableViewStyleInsetGrouped];
    list.projects=RKProjectChild(documents,@"Projects",YES);
    __weak RKController *weakSelf=self;
    __weak RKWorkspaceList *weakList=list;
    list.openProject=^(NSString *folder){
        RKController *controller=weakSelf;RKWorkspaceList *current=weakList;
        if(!controller||!current||controller.busy)return;
        NSURL *project=RKProjectChild(current.projects,folder,YES);if(!project)return;
        RKWorkspace *workspace=[[RKWorkspace alloc] initWithStyle:UITableViewStyleInsetGrouped];workspace.root=project;
        if(controller.selectedSDK){
            workspace.onBuild=^{RKController *c=weakSelf;if(!c||c.busy)return;
                [c.navigationController popToViewController:c animated:NO];c.checkpointLimit=0;[c startNamedProject:folder];};
            workspace.onCheckpoint=^{RKController *c=weakSelf;if(!c||c.busy)return;
                [c.navigationController popToViewController:c animated:NO];c.checkpointLimit=12;[c startNamedProject:folder];};
            workspace.onBenchmark=^{RKController *c=weakSelf;if(!c||c.busy)return;
                UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Local benchmark" message:@"Run 8 local builds. Leave files unchanged and the app open. Stop cancels the series." preferredStyle:UIAlertControllerStyleAlert];
                [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
                [a addAction:[UIAlertAction actionWithTitle:@"Start benchmark" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){[c.navigationController popToViewController:c animated:NO];[c startBenchmark:folder];}]];
                [c.navigationController.topViewController presentViewController:a animated:YES completion:nil];
            };
        }
        [current.navigationController pushViewController:workspace animated:YES];
    };
    [self.navigationController pushViewController:list animated:YES];
}
- (void)pickProjectForBenchmark:(BOOL)benchmark {
    if(self.busy||!self.selectedSDK)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    RKProjectList *list=[[RKProjectList alloc] initWithStyle:UITableViewStyleInsetGrouped];
    list.projects=RKProjectChild(documents,@"Projects",YES);
    __weak RKController *weakSelf=self;
    list.onSelect=^(NSString *folder){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        [controller.navigationController popViewControllerAnimated:!benchmark];
        controller.checkpointLimit=0;
        if(benchmark){
            UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Local benchmark" message:@"Run 2 warmups and 6 measured builds with alternating preprocessing modes. Keep the app open and do not edit the project, SDK, resources or archives. No signing or installation occurs. Stop cancels the series." preferredStyle:UIAlertControllerStyleAlert];
            [a addAction:[UIAlertAction actionWithTitle:@"Cancel" style:UIAlertActionStyleCancel handler:nil]];
            [a addAction:[UIAlertAction actionWithTitle:@"Start benchmark" style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
                [controller startBenchmark:folder];
            }]];
            [controller presentViewController:a animated:YES completion:nil];
        }else [controller startNamedProject:folder];
    };
    list.onCheckpoint=^(NSString *folder){
        RKController *controller=weakSelf;
        if(!controller||controller.busy)return;
        [controller.navigationController popViewControllerAnimated:YES];
        if(benchmark){[controller append:@"Select a project normally to benchmark it, not checkpoint."];return;}
        controller.checkpointLimit=12;
        [controller startNamedProject:folder];
    };
    [self.navigationController pushViewController:list animated:YES];
}
- (void)startBenchmark:(NSString *)name {
    if(self.busy||!self.selectedSDK)return;
    if(NSProcessInfo.processInfo.lowPowerModeEnabled||NSProcessInfo.processInfo.thermalState!=NSProcessInfoThermalStateNominal){
        [self append:@"Benchmark requires nominal thermal state and low power mode off."];return;
    }
    self.benchmarkID=NSUUID.UUID.UUIDString;self.benchmarkRows=@[];
    [self startNamedProject:name];
    if(!self.busy){self.benchmarkID=nil;self.benchmarkRows=nil;}
}
- (void)startNamedProject:(NSString *)name {
    if(self.busy||!self.selectedSDK)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *projects=RKProjectChild(documents,@"Projects",YES);
    NSURL *project=name.length&&![name containsString:@"/"]?RKProjectChild(projects,name,YES):nil;
    if(!project){[self append:@"Project folder not found or invalid. Use a single folder name in Projects."];return;}
    self.projectRoot=project;
    [self startBuild];
}
- (void)start {
    if(self.busy||!self.selectedSDK)return;
    self.projectRoot=nil;self.checkpointLimit=0;
    [self startBuild];
}
- (void)startBuild {
    if(self.busy||!self.selectedSDK)return;
    atomic_store(&RKStopRequested,false);self.stopButton.hidden=NO;self.stopButton.enabled=YES;
    self.busy=YES;self.navigationItem.rightBarButtonItem.enabled=NO;self.statusLabel.text=@"Starting build…";self.selectButton.enabled=NO;self.localSDKButton.enabled=NO;self.buildButton.enabled=NO;self.projectButton.enabled=NO;self.exportButton.enabled=NO;self.diagnosticsButton.enabled=NO;self.ipa=nil;self.lastReport=nil;self.lastLog=nil;
    [self append:@"Starting sequential compiler on a dedicated 16 MiB stack…"];
    NSThread *t=[[NSThread alloc] initWithTarget:self selector:@selector(runBuild) object:nil];t.stackSize=16*1024*1024;[t start];
}
- (void)requestStop {
    if(!self.busy)return;
    atomic_store(&RKStopRequested,true);
    self.stopButton.enabled=NO;self.statusLabel.text=@"Stopping after current stage…";
}
- (void)runBuild {
 @autoreleasepool {
    NSURL *sdk=self.selectedSDK;
    BOOL scoped=!self.sdkIsLocal&&[sdk startAccessingSecurityScopedResource];
    NSURL *root=[[[NSFileManager defaultManager] URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject URLByAppendingPathComponent:[@"Builds/" stringByAppendingString:NSUUID.UUID.UUIDString]];
    NSFileManager *fm=NSFileManager.defaultManager; NSError *error=nil;
    NSString *result=nil;NSURL *ipa=nil;int saved=-1, fd=-1;
    NSURL *logURL=[root URLByAppendingPathComponent:@"build.log"];
    NSURL *reportURL=[root URLByAppendingPathComponent:@"report.json"];
    NSProcessInfo *pi=NSProcessInfo.processInfo;
    NSMutableDictionary *report=[@{@"schema":@1,@"recompkit":[NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleShortVersionString"]?:@"unknown",@"sdk":self.sdkVersion?:@"unknown",@"sdk_source":self.sdkIsLocal?@"local_documents":@"document_picker",@"app_build":[NSBundle.mainBundle objectForInfoDictionaryKey:@"CFBundleVersion"]?:@"unknown",
       @"compiler":([NSString stringWithUTF8String:ioscc_version()?:"unknown"]?:@"unknown"),@"os":pi.operatingSystemVersionString,@"physical_memory_bytes":@(pi.physicalMemory),
       @"active_processors":@(pi.activeProcessorCount),@"thermal_start":@(pi.thermalState),@"status":@"running",@"journal_file":@"stages.ndjson",@"snapshot_interval_stages":@64,
       @"steps":[NSMutableArray array],@"started":[[NSDate date] description]} mutableCopy];
    report[@"detailed_stage_metrics"]=@([NSUserDefaults.standardUserDefaults boolForKey:@"RKDetailedStageMetrics"]);
    report[@"stage_sample_interval"]=@(RK_STAGE_SAMPLE_INTERVAL);
    report[@"phase_timing_semantics"]=@"Work block only; telemetry, journal and surrounding work excluded.";
    report[@"stage_samples"]=@0;report[@"progress_notifications"]=@0;report[@"stage_telemetry_seconds"]=@0;
    report[@"run_id"]=root.lastPathComponent;
    report[@"project_folder"]=self.projectRoot.lastPathComponent?:@"SelfTest";
    NSDictionary *capacity=RKResourceDiagnostics(NSHomeDirectory(),0);
    uint64_t available=[capacity[@"os_proc_available_memory_bytes"] unsignedLongLongValue];
    report[@"execution_policy"]=@{@"effective_workers":@1,
       @"advisory_worker_limit":@(RKAdvisoryWorkerLimit(available,pi.physicalMemory,
          (unsigned)pi.activeProcessorCount,pi.lowPowerModeEnabled||pi.thermalState>=NSProcessInfoThermalStateFair)),
       @"available_memory_bytes":@(available),@"reserve_bytes":@(1024ULL<<20),
       @"assumed_bytes_per_worker":@(512ULL<<20),@"parallel_enabled":@NO,@"independent_read_workers_cap":@([NSUserDefaults.standardUserDefaults boolForKey:@"RKSerialReadChecks"]?1:4),
       @"reason":@"Embedded Clang/LLD and build state remain serialized; independent read-only checks may use up to four workers."};
    NSString *benchmarkID=self.benchmarkID;
    NSArray *prior=self.benchmarkRows;
    if(benchmarkID){report[@"benchmark_id"]=benchmarkID;report[@"benchmark_closed_override"]=@(RKBenchmarkMode((unsigned)prior.count));}
    if(self.checkpointLimit)report[@"checkpoint_limit"]=@(self.checkpointLimit);
    NSTimeInterval started=pi.systemUptime;
    NSDictionary *processStart=RKSampleProcess();report[@"process_start"]=processStart;RKRecordMemorySample(report,processStart);
    NSNumber *diskStart=RKFreeDisk(NSHomeDirectory());if(diskStart)report[@"disk_free_start_bytes"]=diskStart;
    BOOL ok=[fm createDirectoryAtURL:root withIntermediateDirectories:YES attributes:nil error:&error]&&saveReport(report,reportURL);
    if(ok){fd=open(logURL.fileSystemRepresentation,O_CREAT|O_WRONLY|O_TRUNC,0600);saved=dup(STDERR_FILENO);if(fd<0||saved<0||dup2(fd,STDERR_FILENO)<0)ok=NO;}
    @try {
      if(!ok){result=error.localizedDescription?:@"Cannot create build report";}
      else if(self.projectRoot){ipa=RKRunProject(self.projectRoot,sdk,self.sdkVersion,root,report,reportURL,&result);}
      else {
        NSString *resources=NSBundle.mainBundle.resourcePath;
        NSString *clang=[resources stringByAppendingPathComponent:@"toolchain/bin/clang"];
        NSString *resourceDir=[resources stringByAppendingPathComponent:@"toolchain/lib/clang/22"];
        NSArray *names=@[@"helper.c",@"math.cpp",@"main.m",@"bridge.mm"];
        NSArray *langs=@[@"c",@"c++",@"objective-c",@"objective-c++"];
        NSArray *flags=@[@[],@[@"-std=c++20",@"-DRK_MULTIPLIER=6"],@[@"-fobjc-arc"],@[@"-std=c++20",@"-fobjc-arc"]];
        NSMutableArray<NSString *> *objects=[NSMutableArray array];
        NSArray *common=@[clang,@"-target",@"arm64-apple-ios16.0",@"-isysroot",sdk.path,@"-resource-dir",resourceDir,@"-O1",@"-c"];
        NSString *binary=[[root URLByAppendingPathComponent:@"LocalTest"] path];
        NSString *cold=[[root URLByAppendingPathComponent:@"ColdTest"] path];
        NSArray *linkPrefix=@[@"ld",@"-arch",@"arm64",@"-platform_version",@"ios",@"16.0",self.sdkVersion,@"-syslibroot",sdk.path,@"-adhoc_codesign",@"-o"];
        NSArray *linkSuffix=@[@"-framework",@"UIKit",@"-framework",@"Foundation",@"-lSystem",@"-lobjc",@"-lc++"];
        int rc=stage(@"SDK and compiler resource preflight",report,reportURL,^int{
           for(NSString *path in @[[sdk.path stringByAppendingPathComponent:@"System/Library/Frameworks/UIKit.framework/UIKit.tbd"],
               [resourceDir stringByAppendingPathComponent:@"include/stddef.h"],[resources stringByAppendingPathComponent:@"fixtures/math.cpp"]])
             if(![fm isReadableFileAtPath:path]){fprintf(stderr,"Unreadable preflight path: %s\n",path.fileSystemRepresentation);return 2;}
           return 0;
        });
        if(!rc)rc=stage(@"Isolated cache eviction and clear policy",report,reportURL,^int{
            int status=RKCachePolicyTest(root,report);
            return status?:RKClosedPolicySelfTest(root,report);
        });
        if(!rc)rc=stage(@"Expected syntax-error diagnostic",report,reportURL,^int{
           NSString *bad=[[root URLByAppendingPathComponent:@"bad.c"] path],*badObj=[[root URLByAppendingPathComponent:@"bad.o"] path];
           if(![@"int broken( {" writeToFile:bad atomically:YES encoding:NSUTF8StringEncoding error:nil])return 2;
           int failed=invoke([common arrayByAddingObjectsFromArray:@[@"-x",@"c",bad,@"-o",badObj]],NO);
           return failed==1?0:3;
        });
        for(NSUInteger i=0;i<names.count&&!rc;i++){
            NSString *source=[resources stringByAppendingPathComponent:[@"fixtures/" stringByAppendingString:names[i]]];
            NSString *obj=[[root URLByAppendingPathComponent:[names[i] stringByAppendingString:@".o"]] path];
            [objects addObject:obj];
            NSArray *args=[[[common arrayByAddingObjectsFromArray:@[@"-x",langs[i]]] arrayByAddingObjectsFromArray:flags[i]] arrayByAddingObjectsFromArray:@[source,@"-o",obj]];
            rc=stage([@"Cold compile: " stringByAppendingString:names[i]],report,reportURL,^int{return invoke(args,NO);});
        }
        if(!rc)rc=stage(@"Cold link ARM64 device executable",report,reportURL,^int{
           return invoke([[[linkPrefix arrayByAddingObject:cold] arrayByAddingObjectsFromArray:objects] arrayByAddingObjectsFromArray:linkSuffix],YES);
        });
        if(!rc)rc=stage(@"Inspect cold Mach-O",report,reportURL,^int{rk_macho_info info;return rk_macho_check(cold.fileSystemRepresentation,&info)==0?0:4;});
        NSMutableDictionary *before=[NSMutableDictionary dictionary];
        if(!rc)rc=stage(@"Hash all four cold object files",report,reportURL,^int{
           for(NSString *o in objects){NSString *hash=digest(o);if(!hash)return 5;before[o.lastPathComponent]=hash;}
           report[@"cold_object_hashes"]=before;return 0;
        });
        if(!rc)rc=stage(@"Incremental demo: rebuild only math.cpp (6 to 12)",report,reportURL,^int{
           NSString *source=[resources stringByAppendingPathComponent:@"fixtures/math.cpp"];
           return invoke([common arrayByAddingObjectsFromArray:@[@"-x",@"c++",@"-std=c++20",@"-DRK_MULTIPLIER=12",source,@"-o",objects[1]]],NO);
        });
        if(!rc)rc=stage(@"Verify three reused objects and one changed object",report,reportURL,^int{
           NSMutableDictionary *after=[NSMutableDictionary dictionary];
           for(NSUInteger i=0;i<objects.count;i++){
             NSString *o=objects[i],*hash=digest(o);if(!hash)return 5;
             after[o.lastPathComponent]=hash;
             BOOL equal=[hash isEqualToString:before[o.lastPathComponent]];if(equal==(i==1))return 6;
           }
           report[@"incremental_object_hashes"]=after;report[@"reused_objects"]=@3;return 0;
        });
        if(!rc)rc=stage(@"Repeat linker with incremental objects",report,reportURL,^int{
           return invoke([[[linkPrefix arrayByAddingObject:binary] arrayByAddingObjectsFromArray:objects] arrayByAddingObjectsFromArray:linkSuffix],YES);
        });
        if(!rc)rc=stage(@"Validate final Mach-O (iOS device, ARM64, signature command)",report,reportURL,^int{
           rk_macho_info info;if(rk_macho_check(binary.fileSystemRepresentation,&info))return 4;
           report[@"macho"]=@{@"platform":@(info.platform),@"minos_encoded":@(info.minos),@"sdk_encoded":@(info.sdk),@"signature_command_present":@(info.has_signature)};
           return 0;
        });
        NSURL *candidate=[root URLByAppendingPathComponent:@"LocalTest.ipa"];
        if(!rc)rc=stage(@"Package final IPA",report,reportURL,^int{
          NSURL *plist=[root URLByAppendingPathComponent:@"Info.plist"];
          NSDictionary *info=@{@"CFBundleIdentifier":@"dev.recompkit.localtest",@"CFBundleName":@"LocalTest",@"CFBundleDisplayName":@"RecompKit Local Test",@"CFBundleExecutable":@"LocalTest",@"CFBundlePackageType":@"APPL",@"CFBundleVersion":@"2",@"CFBundleShortVersionString":@"1.1",@"MinimumOSVersion":@"16.0",@"UIDeviceFamily":@[@1,@2],@"CFBundleSupportedPlatforms":@[@"iPhoneOS"],@"UILaunchScreen":@{},@"UISupportedInterfaceOrientations":@[@"UIInterfaceOrientationPortrait",@"UIInterfaceOrientationLandscapeLeft",@"UIInterfaceOrientationLandscapeRight"],@"UISupportedInterfaceOrientations~ipad":@[@"UIInterfaceOrientationPortrait",@"UIInterfaceOrientationPortraitUpsideDown",@"UIInterfaceOrientationLandscapeLeft",@"UIInterfaceOrientationLandscapeRight"]};
          NSData *p=[NSPropertyListSerialization dataWithPropertyList:info format:NSPropertyListXMLFormat_v1_0 options:0 error:nil];
          if(!p||![p writeToURL:plist options:NSDataWritingAtomic error:nil])return 7;
          rk_zip_entry entries[]={{"Payload/LocalTest.app/LocalTest",binary.fileSystemRepresentation},{"Payload/LocalTest.app/Info.plist",plist.fileSystemRepresentation}};
          if(rk_zip_store(candidate.fileSystemRepresentation,entries,2))return 8;
          NSString *hash=digest(candidate.path);if(!hash)return 5;report[@"ipa_sha256"]=hash;return 0;
        });
        if(rc){result=[NSString stringWithFormat:@"Suite stopped (exit %d). Export diagnostics. Restart before retrying if linker failed.",rc];}
        else {ipa=candidate;result=@"Suite passed. Export, re-sign and install final IPA. Expected screen: Compiled locally: 84.";}
      }
    } @catch(NSException *ex){result=ex.reason?:@"Unexpected error";}
    report[@"seconds"]=@(pi.systemUptime-started);report[@"thermal_end"]=@(pi.thermalState);
    NSMutableDictionary *phaseSeconds=[NSMutableDictionary dictionary];
    NSTimeInterval measured=0;
    NSMutableArray *preprocessRows=[NSMutableArray array];
    for(NSDictionary *step in report[@"steps"]){
        NSString *name=step[@"name"],*phase=@"other";
        if([name hasPrefix:@"Preprocess:"]){
            phase=@"preprocess";
            if(step[@"seconds"])[preprocessRows addObject:@{@"name":name,@"seconds":step[@"seconds"]}];
        }
        else if([name hasPrefix:@"Object:"]||([name containsString:@"compile"]&&[name hasPrefix:@"Cold"])||[name hasPrefix:@"Incremental demo:"])phase=@"object";
        else if([name hasPrefix:@"Create "]||[name isEqual:@"Publish static library"])phase=@"archive";
        else if([name containsString:@"link"]||[name hasPrefix:@"Link "])phase=@"link";
        else if([name hasPrefix:@"Package "])phase=@"package";
        double seconds=[step[@"seconds"] doubleValue];measured+=seconds;
        phaseSeconds[phase]=@([phaseSeconds[phase] doubleValue]+seconds);
    }
    [preprocessRows sortUsingDescriptors:@[[NSSortDescriptor sortDescriptorWithKey:@"seconds" ascending:NO],[NSSortDescriptor sortDescriptorWithKey:@"name" ascending:YES]]];
    report[@"preprocess_slowest"]=[preprocessRows subarrayWithRange:NSMakeRange(0,MIN((NSUInteger)10,preprocessRows.count))];
    [report removeObjectForKey:@"last_progress_uptime"];
    report[@"phase_seconds"]=phaseSeconds;
    report[@"outside_stage_seconds"]=@(MAX(0.0,[report[@"seconds"] doubleValue]-measured));

    NSDictionary *processEnd=RKSampleProcess();report[@"process_end"]=processEnd;RKRecordMemorySample(report,processEnd);
    NSMutableDictionary *memoryDelta=[NSMutableDictionary dictionary];
    for(NSString *field in @[@"resident_bytes",@"physical_footprint_bytes"]){
        if(processStart[field]&&processEnd[field])
            memoryDelta[field]=@([processEnd[field] longLongValue]-[processStart[field] longLongValue]);
    }
    report[@"memory_delta_bytes"]=memoryDelta;
    report[@"memory_diagnostic_note"]=@"Sampled process memory is not a continuous peak or proof of a leak. Compare start/end across repeated builds.";
    NSNumber *cpu=RKCPUSeconds(processStart,processEnd);if(cpu)report[@"cpu_seconds"]=cpu;
    NSNumber *diskEnd=RKFreeDisk(NSHomeDirectory());if(diskEnd)report[@"disk_free_end_bytes"]=diskEnd;
    if(ipa){NSNumber *outputSize=nil;if([ipa getResourceValue:&outputSize forKey:NSURLFileSizeKey error:NULL]){
        report[@"output_bytes"]=outputSize;report[[ipa.pathExtension isEqualToString:@"a"]?@"archive_bytes":([ipa.pathExtension isEqualToString:@"zip"]?@"framework_bytes":@"ipa_bytes")]=outputSize;
    }}
    if(ipa&&report[@"translation_units"]){
        NSMutableArray *hot=[NSMutableArray array];
        for(NSDictionary *row in report[@"preprocess_slowest"]){
            NSString *source=[row[@"name"] substringFromIndex:[@"Preprocess: " length]];
            NSDictionary *d=report[@"dependency_inventory"][source];
            if(d)[hot addObject:@{@"source":source,@"seconds":row[@"seconds"],@"sdk":d[@"sdk"],@"toolchain":d[@"toolchain"],@"local":d[@"project"],@"other":d[@"other"]}];
        }
        report[@"slow_unit_dependencies"]=hot;
    }
    if(ipa)report[@"output_filename"]=ipa.lastPathComponent;
    BOOL stopped=!ipa&&report[@"stop_reason"]!=nil;
    if(stopped)result=self.projectRoot?@"Build stopped safely. Rerun the same project normally to reuse verified cached objects.":@"Compiler self-test stopped safely. Run the entire self-test again; it does not reuse the project object cache.";
    report[@"status"]=ipa?(self.projectRoot?@"passed_project_build":@"passed_build_suite"):(stopped?@"stopped":@"failed");
    if(ipa&&self.projectRoot&&!benchmarkID&&!report[@"workspace_order"])RKCompareWarm(report);
    NSDictionary *suite=nil;
    if(benchmarkID){
        NSString *failure=atomic_load(&RKStopRequested)?@"User stopped series.":RKBenchmarkViolation(report,prior);
        suite=RKBenchmarkSnapshot(benchmarkID,prior,report,failure);
        report[@"benchmark_suite"]=suite;
    }
    report[@"summary"]=result?:@"Build failed";
    if(!saveReport(report,reportURL)){ipa=nil;result=@"Unable to persist final report.";}
    fflush(stderr);if(saved>=0){dup2(saved,STDERR_FILENO);close(saved);}if(fd>=0)close(fd);
    if(scoped)[sdk stopAccessingSecurityScopedResource];
    NSString *diagnostics=RKLogTail(logURL);
    NSMutableString *quick=[NSMutableString stringWithFormat:@"Wall time: %.3fs",[report[@"seconds"] doubleValue]];
    if(self.projectRoot){
        [quick appendFormat:@" • Objects: %@/%@ hits • Archives: %@ hits",report[@"cache_hits"]?:@0,report[@"translation_units"]?:@0,report[@"archive_cache_hits"]?:@0];
        NSDictionary *closed=report[@"closed_preprocess"];
        if([closed[@"enabled"] boolValue])
            [quick appendFormat:@" • Closed preprocess: %@/%@ hits (%@ bypassed)",closed[@"hits"],closed[@"eligible"],closed[@"bypassed"]];
    }
    NSDictionary *comparison=report[@"warm_comparison"];
    if(comparison)[quick appendFormat:@"\nWarm medians • OFF %@ runs %.3fs • ON %@ runs %.3fs • %@",
        comparison[@"off_count"],[comparison[@"off_median"] doubleValue],comparison[@"on_count"],[comparison[@"on_median"] doubleValue],comparison[@"advice"]];
    NSDictionary *scan=report[@"closed_preprocess"];
    if([scan[@"enabled"] boolValue])[quick appendFormat:@" • Reused scans: %@ • Signature time: %.3fs",scan[@"scan_reuses"],[scan[@"signature_seconds"] doubleValue]];
    if(suite)[quick appendFormat:@"\nBenchmark %@ • %lu/%u • OFF %.3fs • ON %.3fs • %@ %@",
        suite[@"state"],(unsigned long)[suite[@"rows"] count],RK_BENCHMARK_RUNS,
        [suite[@"off_median"] doubleValue],[suite[@"on_median"] doubleValue],suite[@"advice"],suite[@"reason"]];
    dispatch_async(dispatch_get_main_queue(),^{self.busy=NO;self.checkpointLimit=0;self.stopButton.hidden=YES;self.navigationItem.rightBarButtonItem.enabled=YES;self.statusLabel.text=ipa?@"Build complete.":(stopped?@"Build stopped.":@"Build failed.");self.selectButton.enabled=YES;self.localSDKButton.enabled=YES;self.buildButton.enabled=YES;self.projectButton.enabled=YES;self.ipa=ipa;[self.exportButton setTitle:([ipa.pathExtension isEqualToString:@"a"]?@"Export static library (.a)":([ipa.pathExtension isEqualToString:@"zip"]?@"Export framework ZIP":@"Export IPA")) forState:UIControlStateNormal];self.exportButton.enabled=ipa!=nil;self.lastLog=[fm fileExistsAtPath:logURL.path]?logURL:nil;self.lastReport=[fm fileExistsAtPath:reportURL.path]?reportURL:nil;self.diagnosticsButton.enabled=self.lastLog||self.lastReport;[self append:result?:@"Build failed"];if(diagnostics.length&&(!benchmarkID||![suite[@"state"] isEqual:@"running"]))[self append:diagnostics];[self append:quick];[self append:[@"Full log: " stringByAppendingString:logURL.path]];
        if(benchmarkID){
            BOOL more=ipa&&[suite[@"state"] isEqual:@"running"]&&!atomic_load(&RKStopRequested)&&
                UIApplication.sharedApplication.applicationState==UIApplicationStateActive;
            if(more){self.benchmarkRows=suite[@"rows"];[self startBuild];}
            else {self.benchmarkID=nil;self.benchmarkRows=nil;
                if([suite[@"state"] isEqual:@"running"])[self append:@"Benchmark interrupted; no recommendation."]; }
        }
    });
 }
}
// Keep original canonical files unchanged (retention and journal readers depend on them).
// Each shared copy is named by project and full run UUID. Only export known regular files.
- (void)shareDiagnosticsForRun:(NSURL *)run {
    if(self.busy||!run)return;
    NSURL *reportURL=RKProjectChild(run,@"report.json",NO);
    NSDictionary *attrs=reportURL?[NSFileManager.defaultManager attributesOfItemAtPath:reportURL.path error:NULL]:nil;
    NSData *data=attrs&&[attrs[NSFileSize] unsignedLongLongValue]<=16ULL*1024*1024?[NSData dataWithContentsOfURL:reportURL]:nil;
    id raw=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
    NSDictionary *report=[raw isKindOfClass:NSDictionary.class]?raw:@{};
    id manifest=report[@"manifest"];
    id candidate=[manifest isKindOfClass:NSDictionary.class]?manifest[@"name"]:nil;
    if(![candidate isKindOfClass:NSString.class])candidate=report[@"project_folder"];
    if(![candidate isKindOfClass:NSString.class])candidate=@"Build";
    NSMutableString *label=[NSMutableString string];
    NSString *name=candidate;
    for(NSUInteger i=0;i<MIN(name.length,48);i++){
        unichar c=[name characterAtIndex:i];
        BOOL valid=(c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c=='-'||c=='_';
        [label appendFormat:@"%C",valid?c:(unichar)'_'];
    }
    if(!label.length)[label appendString:@"Build"];
    NSString *timestamp=@"";
    id started=report[@"started"];
    if([started isKindOfClass:NSString.class]&&
       [started rangeOfString:@"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} [+]0000$" options:NSRegularExpressionSearch].location!=NSNotFound){
        timestamp=[[[started substringToIndex:19] stringByReplacingOccurrencesOfString:@" " withString:@"T"] stringByReplacingOccurrencesOfString:@":" withString:@"-"];
        timestamp=[timestamp stringByAppendingString:@"Z-"];
    }
    NSString *prefix=[NSString stringWithFormat:@"%@-%@%@",label,timestamp,run.lastPathComponent];
    NSURL *temp=[[NSURL fileURLWithPath:NSTemporaryDirectory() isDirectory:YES]
        URLByAppendingPathComponent:[@"rk-share-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    NSFileManager *fm=NSFileManager.defaultManager;
    NSError *error=nil;
    if(![fm createDirectoryAtURL:temp withIntermediateDirectories:NO attributes:nil error:&error]){
        [self append:@"Cannot create diagnostic export."];return;
    }
    NSMutableArray *files=[NSMutableArray array];
    for(NSString *file in @[@"report.json",@"build.log",@"stages.ndjson"]){
        NSURL *source=RKProjectChild(run,file,NO);
        if(!source)continue;
        NSURL *destination=[temp URLByAppendingPathComponent:[NSString stringWithFormat:@"%@-%@",prefix,file]];
        if(![fm copyItemAtURL:source toURL:destination error:&error]){
            [fm removeItemAtURL:temp error:NULL];[self append:@"Cannot copy diagnostics."];return;
        }
        [files addObject:destination];
    }
    if(!files.count){[fm removeItemAtURL:temp error:NULL];[self append:@"No diagnostics found."];return;}
    UIActivityViewController *a=[[UIActivityViewController alloc] initWithActivityItems:files applicationActivities:nil];
    a.popoverPresentationController.sourceView=self.diagnosticsButton;
    a.completionWithItemsHandler=^(UIActivityType type,BOOL completed,NSArray *returned,NSError *error){
        [NSFileManager.defaultManager removeItemAtURL:temp error:NULL];
    };
    [self presentViewController:a animated:YES completion:nil];
}
- (void)exportDiagnostics {
    [self shareDiagnosticsForRun:(self.lastReport?:self.lastLog).URLByDeletingLastPathComponent];
}
// History exports do not change the currently selected IPA or clear the cache.
// Only completed UUID folders are eligible; interrupted runs remain in Files.
- (void)showBuildHistory {
    if(self.busy)return;
    NSURL *documents=[NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    NSURL *builds=RKProjectChild(documents,@"Builds",YES);
    NSArray *ids=RKOldBuildFolders(builds,0,nil);
    UIAlertController *a=[UIAlertController alertControllerWithTitle:@"Build history"
        message:ids.count?@"Select one of the newest 10 finished builds to export its diagnostics.":@"No finished builds yet."
        preferredStyle:UIAlertControllerStyleAlert];
    __weak RKController *weakSelf=self;
    for(NSUInteger i=0;i<MIN(ids.count,10);i++){
        NSString *runID=ids[i];
        NSURL *run=RKProjectChild(builds,runID,YES);
        NSURL *reportURL=run?RKProjectChild(run,@"report.json",NO):nil;
        NSDictionary *attrs=reportURL?[NSFileManager.defaultManager attributesOfItemAtPath:reportURL.path error:NULL]:nil;
        NSData *data=attrs&&[attrs[NSFileSize] unsignedLongLongValue]<=16ULL*1024*1024?[NSData dataWithContentsOfURL:reportURL]:nil;
        id raw=data?[NSJSONSerialization JSONObjectWithData:data options:0 error:NULL]:nil;
        if(![raw isKindOfClass:NSDictionary.class])continue;
        id manifest=raw[@"manifest"];
        id name=[manifest isKindOfClass:NSDictionary.class]?manifest[@"name"]:nil;
        if(![name isKindOfClass:NSString.class])name=raw[@"project_folder"];
        if(![name isKindOfClass:NSString.class])name=@"Build";
        id date=raw[@"started"];
        NSString *when=[date isKindOfClass:NSString.class]&&[date length]>=16?[date substringToIndex:16]:@"unknown time";
        NSString *label=[NSString stringWithFormat:@"%@ · %@ · %@ · %@",name,when,raw[@"status"]?:@"unknown",[runID substringToIndex:8]];
        [a addAction:[UIAlertAction actionWithTitle:label style:UIAlertActionStyleDefault handler:^(UIAlertAction *action){
            RKController *controller=weakSelf;
            if(!controller||controller.busy)return;
            NSURL *chosen=RKProjectChild(builds,runID,YES);
            if(controller.presentedViewController)
                [controller dismissViewControllerAnimated:YES completion:^{[controller shareDiagnosticsForRun:chosen];}];
            else [controller shareDiagnosticsForRun:chosen];
        }]];
    }
    [a addAction:[UIAlertAction actionWithTitle:@"Done" style:UIAlertActionStyleCancel handler:nil]];
    [self presentViewController:a animated:YES completion:nil];
}
- (void)exportIPA {
    if(!self.ipa)return;UIActivityViewController *a=[[UIActivityViewController alloc] initWithActivityItems:@[self.ipa] applicationActivities:nil];a.popoverPresentationController.sourceView=self.exportButton;[self presentViewController:a animated:YES completion:nil];
}
@end
@interface RKDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation RKDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options{
    self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController=[[UINavigationController alloc] initWithRootViewController:[RKController new]];
    [self.window makeKeyAndVisible];return YES;
}
@end
int main(int argc,char **argv){@autoreleasepool{return UIApplicationMain(argc,argv,nil,NSStringFromClass(RKDelegate.class));}}
