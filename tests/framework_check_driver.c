#include <stdio.h>
#include <string.h>
#include "rk_framework.h"

// usage: framework_check_driver framework|dylib PATH -> prints details, exits with the rk_* reason.
int main(int argc, char **argv) {
    rk_dylib_info info;
    if (argc != 3) return 64;
    int rc = !strcmp(argv[1], "framework") ? rk_framework_check(argv[2], &info)
           : !strcmp(argv[1], "dylib") ? rk_dylib_check(argv[2], &info) : 64;
    if (rc) { fprintf(stderr, "rejected: %d\n", rc); return rc; }
    printf("install_name=%s platform=%u minos=0x%x deps=%u\n", info.install_name, info.platform, info.minos, info.dep_count);
    for (unsigned i = 0; i < info.dep_count; i++) printf("dep=%s\n", info.deps[i]);
    return 0;
}
