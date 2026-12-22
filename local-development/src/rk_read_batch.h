#pragma once
#include <pthread.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

// Small synchronous pool for independent READ-ONLY tasks. Never use to
// call embedded Clang, LLD, cache mutation or report/stdio aggregation.
typedef int (*RKReadTask)(size_t index, void *context);
typedef struct {
    atomic_size_t next;
    size_t count;
    RKReadTask task;
    void *context;
    int *statuses;
} RKReadBatchState;
static inline void *RKReadBatchWorker(void *opaque){
    RKReadBatchState *s=(RKReadBatchState *)opaque;
    for(;;){
        size_t index=atomic_fetch_add_explicit(&s->next,1,memory_order_relaxed);
        if(index>=s->count)break;
        s->statuses[index]=s->task(index,s->context);
    }
    return NULL;
}
// The caller always participates. If thread creation fails, remaining
// tasks are still consumed exactly once by the available participants.
// Returns the first failure in input order, not scheduling order.
static inline int RKRunReadBatch(size_t count,unsigned workers,RKReadTask task,
                                 void *context,unsigned *actual,size_t *failed){
    if(actual)*actual=0;
    if(failed)*failed=SIZE_MAX;
    if(!task||count>2048||!workers||workers>4)return -1;
    if(!count)return 0;
    if(workers>count)workers=(unsigned)count;
    int *statuses=calloc(count,sizeof(*statuses));
    if(!statuses)return -1;
    RKReadBatchState state;
    atomic_init(&state.next,0);
    state.count=count;state.task=task;state.context=context;state.statuses=statuses;
    pthread_t threads[3];unsigned started=0;
    for(unsigned i=1;i<workers;i++){
        if(pthread_create(&threads[started],NULL,RKReadBatchWorker,&state))break;
        started++;
    }
    if(actual)*actual=started+1;
    RKReadBatchWorker(&state);
    // Each handle is a successfully created, joinable, distinct worker.
    for(unsigned i=0;i<started;i++)pthread_join(threads[i],NULL);
    int rc=0;
    for(size_t i=0;i<count;i++)if(statuses[i]){
        rc=statuses[i];if(failed)*failed=i;break;
    }
    free(statuses);
    return rc;
}
