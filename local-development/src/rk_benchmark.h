#pragma once
#include <stdbool.h>
#include "rk_compare.h"
// Two warmups, then interleaved pairs in alternating order, no hidden retries.
#define RK_BENCHMARK_RUNS 8u
static inline int RKBenchmarkMode(unsigned index){
    static const int modes[]={0,1,0,1,1,0,0,1};
    return index<RK_BENCHMARK_RUNS?modes[index]:-1;
}
#ifdef __OBJC__
static NSString *RKBenchmarkViolation(NSDictionary *report,NSArray *prior){
    NSUInteger i=prior.count;
    NSDictionary *c=report[@"closed_preprocess"];
    if(![report[@"status"] isEqual:@"passed_project_build"]||![report[@"product_type"] isEqual:@"app"])
        return @"Project build did not finish as an app.";
    if(!report[@"comparison_scope"]||!c||[c[@"enabled"] boolValue]!=(BOOL)RKBenchmarkMode((unsigned)i))
        return @"Missing or incorrect comparison configuration.";
    if(report[@"preprocess_audit"]||report[@"stop_reason"]||!isfinite([report[@"seconds"] doubleValue])||
       [report[@"seconds"] doubleValue]<=0)return @"Invalid timing or stopped run.";
    if([report[@"thermal_start"] intValue]||[report[@"thermal_end"] intValue]||
       [report[@"maximum_sample_thermal_state"] intValue]||NSProcessInfo.processInfo.lowPowerModeEnabled)
        return @"Thermal state or low power mode changed.";
    NSDictionary *first=prior.firstObject;
    if(i&&![first[@"scope"] isEqual:report[@"comparison_scope"]])return @"Project or compiler inputs changed.";
    if(!report[@"ipa_sha256"]||(i&&![first[@"ipa_sha256"] isEqual:report[@"ipa_sha256"]]))
        return @"IPA digest changed; outputs are not byte-identical.";
    if([c[@"sample_mismatches"] unsignedIntegerValue]||[c[@"reference_mismatches"] unsignedIntegerValue]||
       [c[@"input_changes"] unsignedIntegerValue]||[c[@"driver_fallbacks"] unsignedIntegerValue])
        return @"Preprocessing validation failed.";
    if(i>=2){
        if(![report[@"translation_units"] unsignedIntegerValue]||
           ![report[@"cache_hits"] isEqual:report[@"translation_units"]]||
           [report[@"archive_cache_hits"] unsignedIntegerValue]!=[report[@"manifest"][@"library_targets"] count])
            return @"Measured build was not fully warm.";
        if(RKBenchmarkMode((unsigned)i)&&(![c[@"hits"] unsignedIntegerValue]||[c[@"misses"] unsignedIntegerValue]||
           ![c[@"sample_checks"] unsignedIntegerValue]))return @"Preprocessing cache not warm or no sample checks.";
    }
    return nil;
}
static NSDictionary *RKBenchmarkSnapshot(NSString *ident,NSArray *prior,NSDictionary *report,NSString *failure){
    NSUInteger i=prior.count;
    NSMutableArray *rows=[prior mutableCopy];
    [rows addObject:@{@"run_id":report[@"run_id"]?:@"unknown",@"scope":report[@"comparison_scope"]?:@"",
        @"ipa_sha256":report[@"ipa_sha256"]?:@"",
        @"mode":RKBenchmarkMode((unsigned)i)==1?@"on":@"off",@"warmup":@(i<2),
        @"seconds":report[@"seconds"]?:@0,@"valid":@(failure==nil)}];
    NSMutableArray *off=[NSMutableArray array],*on=[NSMutableArray array];
    for(NSDictionary *r in rows)if([r[@"valid"] boolValue]&&![r[@"warmup"] boolValue])
        [([r[@"mode"] isEqual:@"on"]?on:off) addObject:r[@"seconds"]];
    double a=RKMedianTime(off),b=RKMedianTime(on);
    BOOL complete=!failure&&rows.count==RK_BENCHMARK_RUNS&&off.count==3&&on.count==3;
    int verdict=complete?RKCacheVerdict(a,b,3,3):0;
    return @{@"id":ident,@"rows":rows,@"state":failure?@"aborted":complete?@"complete":@"running",
        @"reason":failure?:@"",@"off_count":@(off.count),@"on_count":@(on.count),
        @"off_median":@(a),@"on_median":@(b),@"advice":complete?(verdict>0?@"prefer on":verdict<0?@"prefer off":@"within 5%"):@"not established"};
}
#endif
