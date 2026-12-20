#ifndef RK_TARGET
#error Missing target forced include
#endif
#if __STDC_VERSION__ != 201112L
#error Expected C11
#endif
extern int rk_mode(void);
int rk_core(void) { return RK_SHARED + RK_TARGET + rk_mode(); }
