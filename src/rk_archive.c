#include "rk_archive.h"
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <limits.h>

static uint32_t le(const unsigned char *p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
static int decimal(const char *p,size_t n,uint64_t *v){
    uint64_t x=0;size_t i=0,digits=0;
    while(i<n&&p[i]==' ')i++;
    for(;i<n&&p[i]>='0'&&p[i]<='9';i++){
        unsigned digit=(unsigned)(p[i]-'0');
        if(x>(UINT64_MAX-digit)/10)return -1;
        x=x*10+digit;digits++;
    }
    for(;i<n;i++)if(p[i]!=' ')return -1;
    if(!digits)return -1;
    *v=x;return 0;
}
static int read_at(FILE *f,uint64_t off,unsigned char *p,size_t n){
    return off>(uint64_t)LONG_MAX||fseek(f,(long)off,SEEK_SET)||fread(p,1,n,f)!=n;
}
static int object(FILE *f,uint64_t off,uint64_t size){
    unsigned char h[32],c[24];unsigned platform=0;
    if(size<32||read_at(f,off,h,sizeof(h))||le(h)!=0xfeedfacf||le(h+4)!=0x0100000c||le(h+12)!=1)return -1;
    uint32_t n=le(h+16),bytes=le(h+20);
    if(bytes>size-32||n>bytes/8||n>100000)return -1;
    uint64_t pos=off+32,left=bytes;
    for(uint32_t i=0;i<n;i++){
        if(left<8||read_at(f,pos,c,8))return -1;
        uint32_t type=le(c),len=le(c+4);
        if(len<8||len>left||(len&7))return -1;
        if(type==0x32){
            if(len<24||read_at(f,pos,c,24)||le(c+8)!=2||le(c+20)>(len-24)/8||platform)return -1;
            platform=2;
        }else if(type==0x25){ /* LC_VERSION_MIN_IPHONEOS */
            if(len<16||platform)return -1;
            platform=2;
        }else if(type==0x24||type==0x2f||type==0x30){return -1;} /* other legacy platforms */
        pos+=len;left-=len;
    }
    return left||platform!=2?-1:0;
}
int rk_archive_check(const char *path,unsigned *objects){
    if(!path||!objects)return -1;
    *objects=0;FILE *f=fopen(path,"rb");if(!f)return -1;
    int rc=-1,indexed=0;unsigned count=0,members=0;unsigned char magic[8],header[60];
    if(fseek(f,0,SEEK_END))goto done;
    long end=ftell(f);
    if(end<8||read_at(f,0,magic,8)||memcmp(magic,"!<arch>\n",8))goto done;
    uint64_t total=(uint64_t)end,pos=8;
    while(pos<total){
        if(total-pos<60||++members>1000000||read_at(f,pos,header,60)||memcmp(header+58,"\x60\n",2))goto done;
        uint64_t size;
        if(decimal((const char *)header+48,10,&size)||size>total-pos-60)goto done;
        uint64_t off=pos+60,data=size;
        char name[256]={0};memcpy(name,header,16);
        size_t len=16;while(len&&name[len-1]==' ')name[--len]=0;
        if(!strncmp(name,"#1/",3)){
            uint64_t name_bytes;
            if(decimal(name+3,strlen(name+3),&name_bytes)||!name_bytes||name_bytes>=sizeof(name)||name_bytes>data)goto done;
            memset(name,0,sizeof(name));
            if(read_at(f,off,(unsigned char *)name,(size_t)name_bytes))goto done;
            off+=name_bytes;data-=name_bytes;
        }
        if(!strcmp(name,"/")||!strcmp(name,"/SYM64/")||!strcmp(name,"__.SYMDEF")||!strcmp(name,"__.SYMDEF SORTED")||
           !strcmp(name,"__.SYMDEF_64")||!strcmp(name,"__.SYMDEF_64 SORTED")||!strcmp(name,"__.SYMDEF/")){
            if(!data)goto done;
            indexed=1;
        }else if(!strcmp(name,"//")){
            /* GNU long-name table; LLD validates references. */
        }else{
            if(object(f,off,data))goto done;
            count++;
        }
        pos+=60+size;
        if(size&1){if(pos>=total)goto done;pos++;}
    }
    if(pos==total&&count&&indexed){*objects=count;rc=0;}
done:
    fclose(f);return rc;
}
