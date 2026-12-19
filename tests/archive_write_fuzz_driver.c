#define _POSIX_C_SOURCE 200809L
#include "rk_archive.h"
#include "rk_archive_write.h"
#include <errno.h>
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* argv: <seed object> <companion object> <iterations> <scratch directory>.
   Mutates the seed, writes an archive, and checks the writer invariants. */
static uint32_t state=0x9e3779b9u;
static uint32_t rnd(void){state^=state<<13;state^=state>>17;state^=state<<5;return state;}
static uint32_t le(const unsigned char *p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
/* Fixed-width decimal header field: digits, then optional spaces; rejects overflow. */
static int field(const unsigned char *p,size_t width,size_t *v){
    size_t x=0,i=0;
    while(i<width&&p[i]>='0'&&p[i]<='9'){unsigned d=p[i]-'0';if(x>(SIZE_MAX-d)/10)return 0;x=x*10+d;i++;}
    if(!i)return 0;
    for(;i<width;i++)if(p[i]!=' ')return 0;
    *v=x;return 1;
}
static int exists(const char *p){return access(p,F_OK)==0;}
static unsigned char *slurp(const char *path,size_t *n){
    FILE *f=fopen(path,"rb");if(!f)return NULL;
    if(fseek(f,0,SEEK_END)){fclose(f);return NULL;}
    long len=ftell(f);if(len<0||fseek(f,0,SEEK_SET)){fclose(f);return NULL;}
    unsigned char *p=malloc((size_t)len+1);
    if(!p||fread(p,1,(size_t)len,f)!=(size_t)len){free(p);fclose(f);return NULL;}
    fclose(f);*n=(size_t)len;return p;
}
/* Independent structural check of the generated symbol index. */
static int index_ok(const unsigned char *a,size_t n,size_t members){
    if(n<68||memcmp(a,"!<arch>\n",8)||memcmp(a+8,"#1/",3))return 0;
    uint32_t headers[8];size_t count=0;
    size_t pos=8;
    while(pos<n){
        if(n-pos<60||count>=8)return 0;
        headers[count++]=(uint32_t)pos;
        size_t size;
        if(!field(a+pos+48,10,&size)||size>n-pos-60)return 0;
        pos+=60+size;
    }
    if(pos!=n||count!=members+1)return 0;
    size_t name;
    if(!field(a+8+3,13,&name)||name>n-68||n-68-name<8)return 0;
    size_t table=8+60+name;
    uint32_t bytes=le(a+table);
    if(bytes%8||bytes>n-table-8)return 0;
    uint32_t strings=le(a+table+4+bytes);
    if(strings>n-table-8-bytes)return 0;
    for(uint32_t i=0;i<bytes;i+=8){
        uint32_t s=le(a+table+4+i),m=le(a+table+8+i);
        if(s>=strings||!memchr(a+table+8+bytes+s,0,strings-s))return 0;
        size_t k=1;for(;k<count;k++)if(headers[k]==m)break;
        if(k==count)return 0;
    }
    return 1;
}
int main(int argc,char **argv){
    if(argc!=5)return 2;
    char *end=NULL;errno=0;unsigned long iterations=strtoul(argv[3],&end,10);
    if(errno||!*argv[3]||*end||!iterations||iterations>UINT_MAX)return 2;
    size_t n=0,good_len=0;unsigned char *seed=slurp(argv[1],&n),*good=slurp(argv[2],&good_len);
    if(!seed||!good||!n||!good_len)return 2;
    char mutant[4096],companion[4096],out[4096],again[4096];
    snprintf(mutant,sizeof(mutant),"%s/m.o",argv[4]);snprintf(companion,sizeof(companion),"%s/g.o",argv[4]);
    snprintf(out,sizeof(out),"%s/out.a",argv[4]);snprintf(again,sizeof(again),"%s/again.a",argv[4]);
    FILE *g=fopen(companion,"wb");if(!g||fwrite(good,1,good_len,g)!=good_len||fclose(g))return 2;
    unsigned accepted=0;unsigned char *data=malloc(n);if(!data)return 2;
    for(unsigned long it=0;it<iterations;it++){
        size_t len=n;memcpy(data,seed,n);
        for(unsigned e=1+rnd()%4;e;e--){
            switch(rnd()%4){
            case 0:data[rnd()%len]^=(unsigned char)(1u<<(rnd()%8));break;
            case 1:data[rnd()%len]=(unsigned char)rnd();break;
            case 2:if(len>1)len=1+rnd()%(len-1);break;
            default:{size_t p=rnd()%len;uint32_t v=rnd()%3?0xffffffffu:rnd();for(unsigned b=0;b<4&&p+b<len;b++)data[p+b]=(unsigned char)(v>>(8*b));}
            }
        }
        FILE *f=fopen(mutant,"wb");if(!f||fwrite(data,1,len,f)!=len||fclose(f))return 2;
        const char *paths[]={mutant,companion};
        int rc=rk_archive_write(out,paths,2);
        if(rc){
            if(exists(out)){fprintf(stderr,"partial output after failure (iteration %lu)\n",it);return 1;}
            continue;
        }
        accepted++;
        size_t an=0,bn=0;unsigned char *a=slurp(out,&an);
        if(!a||!index_ok(a,an,2)){fprintf(stderr,"invalid index (iteration %lu)\n",it);return 1;}
        if(rk_archive_write(again,paths,2)){fprintf(stderr,"second write failed (iteration %lu)\n",it);return 1;}
        unsigned char *b=slurp(again,&bn);
        if(!b||an!=bn||memcmp(a,b,an)){fprintf(stderr,"nondeterministic output (iteration %lu)\n",it);return 1;}
        free(a);free(b);unlink(out);unlink(again);
    }
    printf("%u/%lu accepted\n",accepted,iterations);
    free(seed);free(good);free(data);
    return 0;
}
