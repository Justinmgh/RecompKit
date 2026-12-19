#include "rk_archive_write.h"
#include <stdio.h>
#include <stdlib.h>
int main(int argc,char **argv){
    if(argc<3)return 2;
    if(rk_archive_write(argv[1],(const char *const *)(argv+2),(size_t)(argc-2))){
        fputs("archive creation failed\n",stderr);return 1;
    }
    return 0;
}
