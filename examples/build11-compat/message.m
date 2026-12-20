#import <Foundation/Foundation.h>
#include <zlib.h>
#ifdef RK_TARGET
#error Target header leaked into app
#endif
extern int rk_core(void);
NSString *rk_message(void) {
    unsigned long checksum=adler32(1,(const Bytef *)"abc",3);
    return [NSString stringWithFormat:@"%d / %lu",rk_core()+RK_SHARED,checksum];
}
