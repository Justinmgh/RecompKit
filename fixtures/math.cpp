#include <vector>
extern "C" int rk_factor(void);
#ifndef RK_MULTIPLIER
#define RK_MULTIPLIER 6
#endif
extern "C" int rk_answer(void) {
    std::vector<int> values{RK_MULTIPLIER, rk_factor()};
    return values[0] * values[1];
}
