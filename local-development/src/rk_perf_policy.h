#pragma once
#include <stdbool.h>
#include <stddef.h>
// Sampling never removes journal records or cancellation boundaries.
#define RK_STAGE_SAMPLE_INTERVAL 8u
#define RK_PROGRESS_INTERVAL_SECONDS 0.1
static inline bool RKSampleStage(size_t ordinal,bool unit,bool detailed){
    return detailed||!unit||(ordinal%RK_STAGE_SAMPLE_INTERVAL)<2;
}
static inline bool RKNotifyStage(bool unit,bool havePrevious,double now,double previous){
    return !unit||!havePrevious||now<previous||now-previous>=RK_PROGRESS_INTERVAL_SECONDS;
}
typedef enum { RKShadowNew, RKShadowChanged, RKShadowMatch, RKShadowMismatch } RKShadowState;
static inline RKShadowState RKClassifyShadow(bool previous,bool sameFingerprint,bool sameOutput){
    if(!previous)return RKShadowNew;
    if(!sameFingerprint)return RKShadowChanged;
    return sameOutput?RKShadowMatch:RKShadowMismatch;
}
