#ifndef RK_TARGET
#error Missing target forced include
#endif
int rk_core(void) { return RK_SHARED + RK_TARGET; }
