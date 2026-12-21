/* Host CLI for the exact archive validator used by RecompKit. */
#include "rk_archive.h"
#include <stdio.h>

int main(int argc, char **argv) {
    unsigned objects = 0;
    if (argc != 2) {
        fprintf(stderr, "usage: check-rk-archive ARCHIVE.a\n");
        return 2;
    }
    if (rk_archive_check(argv[1], &objects) != 0) {
        fprintf(stderr, "archive rejected: %s\n", argv[1]);
        return 1;
    }
    printf("%u\n", objects);
    return 0;
}
