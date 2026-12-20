#include "rk_resources.h"
#include "rk_zip.h"
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
// usage: driver ROOT RESERVED_CSV REL...  prints "name size" lines; exit 0 ok, 3 rejected
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    const char *reserved[8]; size_t rn = 0;
    for (char *t = strtok(argv[2], ","); t && rn < 8; t = strtok(NULL, ",")) reserved[rn++] = t;
    rk_resource *items; size_t n; unsigned long long bytes;
    if (rk_resources_collect(argv[1], (const char *const *)&argv[3], (size_t)argc - 3, reserved, rn, &items, &n, &bytes)) return 3;
    for (size_t i = 0; i < n; i++) printf("%s\n", items[i].name);
    printf("bytes %llu\n", bytes);
    const char *output=getenv("RK_TEST_ZIP");
    if(output && n){
        rk_zip_entry *entries=calloc(n,sizeof(*entries));
        if(!entries){rk_resources_free(items,n);return 4;}
        for(size_t i=0;i<n;i++)entries[i]=(rk_zip_entry){items[i].name,items[i].path};
        int rc=rk_zip_store(output,entries,n);free(entries);
        if(rc){rk_resources_free(items,n);return 4;}
    }
    rk_resources_free(items, n);
    return 0;
}
