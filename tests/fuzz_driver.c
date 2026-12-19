#include "rk_archive.h"
#include "rk_macho.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Deterministic mutation fuzzer: argv = <macho|archive> <seed> <iterations> <scratch>. */
static uint32_t state=0x12345678u;
static uint32_t rnd(void){state^=state<<13;state^=state>>17;state^=state<<5;return state;}
int main(int argc,char **argv){
    if(argc!=5)return 2;
    int macho=!strcmp(argv[1],"macho");
    FILE *f=fopen(argv[2],"rb");if(!f)return 2;
    unsigned char seed[65536];size_t n=fread(seed,1,sizeof(seed),f);fclose(f);
    unsigned iterations=(unsigned)strtoul(argv[3],NULL,10),accepted=0;
    unsigned char data[65536];
    for(unsigned i=0;i<iterations;i++){
        size_t len=n;memcpy(data,seed,n);
        unsigned edits=1+rnd()%4;
        while(edits--){
            switch(rnd()%4){
            case 0:data[rnd()%len]^=(unsigned char)(1u<<(rnd()%8));break;
            case 1:data[rnd()%len]=(unsigned char)rnd();break;
            case 2:if(len>1)len=rnd()%len;break;
            default:{size_t p=rnd()%len;if(p+4<=len){uint32_t v=rnd()%3?0xffffffffu:rnd();memcpy(data+p,&v,4);}}
            }
            if(!len)len=1;
        }
        FILE *o=fopen(argv[4],"wb");if(!o)return 2;
        fwrite(data,1,len,o);fclose(o);
        if(macho){rk_macho_info info;if(!rk_macho_check(argv[4],&info))accepted++;}
        else{unsigned objects;if(!rk_archive_check(argv[4],&objects))accepted++;}
    }
    printf("%u/%u accepted\n",accepted,iterations);
    return 0;
}
