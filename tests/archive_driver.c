#include "rk_archive.h"
#include <stdio.h>
int main(int argc,char **argv){unsigned n=0;if(argc!=2||rk_archive_check(argv[1],&n))return 1;printf("Archive: %u ARM64 iOS objects\n",n);return 0;}
