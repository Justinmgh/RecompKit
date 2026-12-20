#include <rk_vendor.h>
#ifdef __STRICT_ANSI__
#error GNU C++ mode was not enabled
#endif
static_assert(__cplusplus == 201703L, "Expected C++17");
extern "C" int rk_mode(void) {
    return RK_VENDOR_VALUE - 9 + RK_TARGET - RK_TARGET;
}
