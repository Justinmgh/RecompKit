#import <Foundation/Foundation.h>
#include <string>
extern "C" int rk_answer(void);
extern "C" NSString *rk_message(void) {
    std::string prefix = "Compiled locally: ";
    return [NSString stringWithFormat:@"%s%d", prefix.c_str(), rk_answer()];
}
