#pragma once
#include <stdint.h>

// Advisory capacity only. The embedded compiler is NOT reentrant.
// Zero available memory means unknown, not unlimited.
static inline unsigned RKAdvisoryWorkerLimit(uint64_t available, uint64_t physical,
                                             unsigned processors, int constrained) {
    const uint64_t reserve = UINT64_C(1024)*1024*1024;
    const uint64_t per_worker = UINT64_C(512)*1024*1024;
    if (constrained || processors < 2 || !available || !physical) return 1;
    uint64_t usable = available < physical ? available : physical;
    if (usable <= reserve) return 1;
    uint64_t workers = (usable-reserve)/per_worker;
    if (workers > processors) workers = processors;
    if (workers > 4) workers = 4;
    return workers ? (unsigned)workers : 1;
}
// Independent reads only. A 4-reader batch is not 4 compiler invocations.
static inline unsigned RKReadWorkerLimit(uint64_t available,uint64_t physical,unsigned processors,int constrained,
                                        unsigned requested,unsigned jobs){
    if(jobs<8||requested<2)return 1;
    unsigned allowed=RKAdvisoryWorkerLimit(available,physical,processors,constrained);
    unsigned cap=jobs>=32?4:2;
    if(cap>requested)cap=requested;
    return allowed<cap?allowed:cap;
}
