#include <stdint.h>
extern "C" uint32_t rk30_core(uint32_t);
extern "C" uint32_t rk30_base(uint32_t x){return rk30_core(x)^0x1234u;}
