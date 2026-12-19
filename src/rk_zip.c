#include "rk_zip.h"
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <limits.h>
typedef struct { uint32_t crc, size, offset; uint16_t n; } meta;
static int u16(FILE *f,uint16_t v){return fputc(v&255,f)==EOF||fputc(v>>8,f)==EOF;}
static int u32(FILE *f,uint32_t v){return u16(f,(uint16_t)v)||u16(f,(uint16_t)(v>>16));}
static uint32_t crc_step(uint32_t c,const unsigned char *p,size_t n){
  while(n--){c^=*p++;for(int i=0;i<8;i++)c=(c>>1)^(0xedb88320u&(0u-(c&1u)));}return c;
}
static int valid(const char *n){
  if(!n||!*n||*n=='/'||strchr(n,'\\')||strchr(n,':'))return 0;
  const char *p=n; while(*p){const char *q=strchr(p,'/');size_t k=q?(size_t)(q-p):strlen(p);
    if(!k||(k==1&&p[0]=='.')||(k==2&&p[0]=='.'&&p[1]=='.'))return 0;
    if(!q)return 1;
    p=q+1;
  }
  return 0;
}
static int offset(FILE *f,uint32_t *v){long x=ftell(f);if(x<0||(unsigned long)x>=UINT32_MAX)return 1;*v=(uint32_t)x;return 0;}
static int bytes(FILE *f,const void *p,size_t n){return fwrite(p,1,n,f)!=n;}
int rk_zip_store(const char *out,const rk_zip_entry *e,size_t n){
  if(!out||!e||!n||n>UINT16_MAX)return -1;
  for(size_t i=0;i<n;i++){if(!valid(e[i].name)||!e[i].path||strlen(e[i].name)>UINT16_MAX)return -1;
    for(size_t j=0;j<i;j++)if(!strcmp(e[i].name,e[j].name))return -1;}
  meta *m=calloc(n,sizeof(*m));if(!m)return -1;
  FILE *f=fopen(out,"wb");if(!f){free(m);return -1;}
  FILE *in=NULL;unsigned char buf[65536];int fail=1;uint32_t cd=0,end=0;
  for(size_t i=0;i<n;i++){
    in=fopen(e[i].path,"rb");if(!in)goto done;
    uint64_t sz=0;uint32_t c=UINT32_MAX;size_t k;
    while((k=fread(buf,1,sizeof(buf),in))){sz+=k;if(sz>=UINT32_MAX)goto done;c=crc_step(c,buf,k);}
    if(ferror(in)||fseek(in,0,SEEK_SET))goto done;
    m[i]=(meta){c^UINT32_MAX,(uint32_t)sz,0,(uint16_t)strlen(e[i].name)};
    if(offset(f,&m[i].offset)||u32(f,0x04034b50)||u16(f,20)||u16(f,0x800)||u16(f,0)||u16(f,0)||u16(f,0x21)||u32(f,m[i].crc)||u32(f,m[i].size)||u32(f,m[i].size)||u16(f,m[i].n)||u16(f,0)||bytes(f,e[i].name,m[i].n))goto done;
    uint64_t copied=0;uint32_t check=UINT32_MAX;
    while((k=fread(buf,1,sizeof(buf),in))){copied+=k;check=crc_step(check,buf,k);if(copied>sz||bytes(f,buf,k))goto done;}
    if(ferror(in)||copied!=sz||(check^UINT32_MAX)!=m[i].crc)goto done;
    fclose(in);in=NULL;
  }
  if(offset(f,&cd))goto done;
  for(size_t i=0;i<n;i++){
    uint32_t attr=(i==0?0100755u:0100644u)<<16;
    if(u32(f,0x02014b50)||u16(f,0x314)||u16(f,20)||u16(f,0x800)||u16(f,0)||u16(f,0)||u16(f,0x21)||u32(f,m[i].crc)||u32(f,m[i].size)||u32(f,m[i].size)||u16(f,m[i].n)||u16(f,0)||u16(f,0)||u16(f,0)||u16(f,0)||u32(f,attr)||u32(f,m[i].offset)||bytes(f,e[i].name,m[i].n))goto done;
  }
  if(offset(f,&end)||u32(f,0x06054b50)||u16(f,0)||u16(f,0)||u16(f,(uint16_t)n)||u16(f,(uint16_t)n)||u32(f,end-cd)||u32(f,cd)||u16(f,0))goto done;
  fail=0;
done:
  if(in)fclose(in);
  if(fclose(f))fail=1;
  free(m);
  if(fail)remove(out);
  return fail?-1:0;
}
