#ifndef RK_GRAPH_H
#define RK_GRAPH_H
#include <stdint.h>
/* Stable topological order, masks refer to declaration indices. */
static inline int RKGraphOrder(unsigned n,const uint32_t *deps,uint32_t roots,unsigned *order){
    if(!n||n>16||!deps||!order)return 1;
    uint32_t all=(1u<<n)-1,needed=roots;
    if(!roots||(roots&~all))return 1;
    for(unsigned i=0;i<n;i++)if((deps[i]&~all)||(deps[i]&(1u<<i)))return 1;
    for(unsigned pass=0;pass<n;pass++)for(unsigned i=0;i<n;i++)if(needed&(1u<<i))needed|=deps[i];
    if(needed!=all)return 2;
    uint32_t done=0;
    for(unsigned pos=0;pos<n;pos++){
        unsigned i=0;
        for(;i<n;i++)if(!(done&(1u<<i))&&!(deps[i]&~done))break;
        if(i==n)return 3;
        order[pos]=i;done|=1u<<i;
    }
    return 0;
}
#endif
