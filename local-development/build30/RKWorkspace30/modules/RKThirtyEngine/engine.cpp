#include <stdint.h>
extern "C" uint32_t rk30_base(uint32_t);
extern "C" uint32_t rk30_version(){return 30u;}
extern "C" uint32_t rk30_result(){return rk30_base(42u)*3u+7u;}
