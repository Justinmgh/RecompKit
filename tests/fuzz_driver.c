#include "rk_archive.h"
#include "rk_macho.h"
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>

/* Deterministic mutation fuzzer: argv = <macho|archive> <seed> <iterations> <scratch>. */
static uint32_t state=0x12345678u;
static uint32_t rnd(void){state^=state<<13;state^=state>>17;state^=state<<5;return state;}
static int check(int macho,const char *path){
    if(macho){rk_macho_info info;return rk_macho_check(path,&info);}
    unsigned objects;return rk_archive_check(path,&objects);
}
int main(int argc,char **argv){
    if(argc!=5)return 2;
    int macho=!strcmp(argv[1],"macho");
    if(!macho&&strcmp(argv[1],"archive"))return 2;
    char *end=NULL;errno=0;
    unsigned long count=strtoul(argv[3],&end,10);
    if(errno||!end||!*argv[3]||*end||argv[3][0]=='-'||!count||count>UINT_MAX)return 2;
    unsigned iterations=(unsigned)count,accepted=0;
    FILE *f=fopen(argv[2],"rb");if(!f)return 2;
    unsigned char seed[65536];size_t n=fread(seed,1,sizeof(seed),f);
    int bad=ferror(f)||!n||fgetc(f)!=EOF||ferror(f);
    if(fclose(f)||bad||check(macho,argv[2]))return 2;
    unsigned char data[65536];
    for(unsigned i=0;i<iterations;i++){
        size_t len=n;memcpy(data,seed,n);
        unsigned edits=1+rnd()%4;
        while(edits--){
            switch(rnd()%4){
            case 0:{size_t p=rnd()%len;unsigned bit=rnd()%8;data[p]^=(unsigned char)(1u<<bit);break;}
            case 1:{size_t p=rnd()%len;data[p]=(unsigned char)rnd();break;}
            case 2:if(len>1)len=rnd()%len;break;
            default:{size_t p=rnd()%len;if(p+4<=len){uint32_t v=rnd()%3?0xffffffffu:rnd();data[p]=(unsigned char)v;data[p+1]=(unsigned char)(v>>8);data[p+2]=(unsigned char)(v>>16);data[p+3]=(unsigned char)(v>>24);}}
            }
            if(!len)len=1;
        }
        FILE *o=fopen(argv[4],"wb");if(!o)return 2;
        bad=fwrite(data,1,len,o)!=len;
        if(fclose(o)||bad)return 2;
        if(!check(macho,argv[4]))accepted++;
    }
    printf("%u/%u accepted\n",accepted,iterations);
    return 0;
}
