#pragma once
#include <math.h>
// Positive values mean the cache took longer. Require a margin before recommending.
static inline int RKCacheVerdict(double off,double on,unsigned nOff,unsigned nOn){
    if(nOff<3||nOn<3||!isfinite(off)||!isfinite(on)||off<=0||on<=0)return 0;
    if(on<off*0.95)return 1;
    if(on>off*1.05)return -1;
    return 0;
}
#ifdef __OBJC__
static double RKMedianTime(NSArray *items){
    NSArray *sorted=[items sortedArrayUsingSelector:@selector(compare:)];
    NSUInteger n=sorted.count;
    return n?([sorted[(n-1)/2] doubleValue]+[sorted[n/2] doubleValue])/2.0:0;
}
static void RKCompareWarm(NSMutableDictionary *report){
    @try {
        NSDictionary *c=report[@"closed_preprocess"];
        NSUInteger total=[report[@"translation_units"] unsignedIntegerValue];
        if(!total||!c||report[@"preprocess_audit"]||!report[@"comparison_scope"]||
           [report[@"cache_hits"] unsignedIntegerValue]!=total||
           [report[@"archive_cache_hits"] unsignedIntegerValue]!=[report[@"manifest"][@"library_targets"] count]||
           ![report[@"product_type"] isEqual:@"app"]||
           [report[@"thermal_start"] intValue]||[report[@"thermal_end"] intValue]||
           [report[@"maximum_sample_thermal_state"] intValue]||NSProcessInfo.processInfo.lowPowerModeEnabled)return;
        BOOL on=[c[@"enabled"] boolValue];
        if(on&&(![c[@"hits"] unsignedIntegerValue]||[c[@"misses"] unsignedIntegerValue]||
           [c[@"sample_mismatches"] unsignedIntegerValue]||[c[@"driver_fallbacks"] unsignedIntegerValue]))return;
        NSUserDefaults *defaults=NSUserDefaults.standardUserDefaults;
        NSString *key=@"RKWarmComparison23";
        NSDictionary *old=[defaults dictionaryForKey:key];
        if(![old[@"scope"] isEqual:report[@"comparison_scope"]])old=nil;
        NSMutableArray *off=[old[@"off"] mutableCopy]?:[NSMutableArray array];
        NSMutableArray *enabled=[old[@"on"] mutableCopy]?:[NSMutableArray array];
        NSMutableArray *list=on?enabled:off;
        [list addObject:report[@"seconds"]];
        while(list.count>5)[list removeObjectAtIndex:0];
        double a=RKMedianTime(off),b=RKMedianTime(enabled);
        int verdict=RKCacheVerdict(a,b,(unsigned)off.count,(unsigned)enabled.count);
        NSString *hint=off.count<3||enabled.count<3?@"collecting":verdict>0?@"prefer on":verdict<0?@"prefer off":@"within 5%";
        report[@"warm_comparison"]=@{@"off_count":@(off.count),@"on_count":@(enabled.count),
            @"off_median":@(a),@"on_median":@(b),@"advice":hint};
        [defaults setObject:@{@"scope":report[@"comparison_scope"],@"on":enabled,@"off":off} forKey:key];
    }@catch(NSException *ex){(void)ex;report[@"comparison_unavailable"]=@YES;}
}
#endif
