#include "rk_resources.h"
#include <stdio.h>
#include <string.h>
// usage: driver ROOT RESERVED_CSV REL...  prints "name size" lines; exit 0 ok, 3 rejected
int main(int argc, char **argv) {
    if (argc < 4) return 2;
    const char *reserved[8]; size_t rn = 0;
    for (char *t = strtok(argv[2], ","); t && rn < 8; t = strtok(NULL, ",")) reserved[rn++] = t;
    rk_resource *items; size_t n; unsigned long long bytes;
    if (rk_resources_collect(argv[1], (const char *const *)&argv[3], (size_t)argc - 3, reserved, rn, &items, &n, &bytes)) return 3;
    for (size_t i = 0; i < n; i++) printf("%s\n", items[i].name);
    printf("bytes %llu\n", bytes);
    rk_resources_free(items, n);
    return 0;
}
