#pragma once
#import <Foundation/Foundation.h>
#include <mach/mach.h>
#include <mach/task_info.h>
#include <sys/resource.h>
#include <stddef.h>

static NSDictionary *RKSampleProcess(void){
    NSMutableDictionary *metrics=[NSMutableDictionary dictionary];
    struct rusage usage;
    if(getrusage(RUSAGE_SELF,&usage)==0){
        metrics[@"cpu_user_us"]=@((uint64_t)usage.ru_utime.tv_sec*1000000+usage.ru_utime.tv_usec);
        metrics[@"cpu_system_us"]=@((uint64_t)usage.ru_stime.tv_sec*1000000+usage.ru_stime.tv_usec);
    }
    mach_task_basic_info_data_t basic={0};
    mach_msg_type_number_t count=MACH_TASK_BASIC_INFO_COUNT;
    if(task_info(mach_task_self(),MACH_TASK_BASIC_INFO,(task_info_t)&basic,&count)==KERN_SUCCESS)
        metrics[@"resident_bytes"]=@(basic.resident_size);
    task_vm_info_data_t vm={0};
    count=TASK_VM_INFO_COUNT;
    if(task_info(mach_task_self(),TASK_VM_INFO,(task_info_t)&vm,&count)==KERN_SUCCESS &&
       count*sizeof(natural_t)>=offsetof(task_vm_info_data_t,phys_footprint)+sizeof(vm.phys_footprint))
        metrics[@"physical_footprint_bytes"]=@(vm.phys_footprint);
    return metrics;
}
static void RKRecordMemorySample(NSMutableDictionary *report,NSDictionary *sample){
    for(NSString *field in @[@"resident_bytes",@"physical_footprint_bytes"]){
        NSNumber *bytes=sample[field];
        if(!bytes)continue;
        NSString *key=[@"peak_sample_" stringByAppendingString:field];
        if(!report[key]||[bytes unsignedLongLongValue]>[report[key] unsignedLongLongValue])report[key]=bytes;
    }
}
static NSNumber *RKCPUSeconds(NSDictionary *before,NSDictionary *after){
    if(!before[@"cpu_user_us"]||!before[@"cpu_system_us"]||!after[@"cpu_user_us"]||!after[@"cpu_system_us"])return nil;
    double start=[before[@"cpu_user_us"] doubleValue]+[before[@"cpu_system_us"] doubleValue];
    double end=[after[@"cpu_user_us"] doubleValue]+[after[@"cpu_system_us"] doubleValue];
    return end>=start?@((end-start)/1000000.0):nil;
}
static NSNumber *RKFreeDisk(NSString *path){
    return [NSFileManager.defaultManager attributesOfFileSystemForPath:path error:NULL][NSFileSystemFreeSize];
}
