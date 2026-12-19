#include "rk_macho.h"
#include <stdio.h>
#include <stdint.h>
#include <string.h>
static uint32_t le(const unsigned char *p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
int rk_macho_check(const char *path,rk_macho_info *out){
  if(!path||!out)return -1;
  memset(out,0,sizeof(*out));
  FILE *f=fopen(path,"rb");if(!f)return -1;
  int rc=-1;unsigned char h[32],c[24];unsigned got=0,signature=0;
  if(fseek(f,0,SEEK_END))goto done;
  long len=ftell(f);
  if(len<32||fseek(f,0,SEEK_SET)||fread(h,1,32,f)!=32)goto done;
  if(le(h)!=0xfeedfacf||le(h+4)!=0x0100000c||le(h+12)!=2)goto done;
  uint32_t n=le(h+16),sz=le(h+20);uint64_t left=sz;
  if((uint64_t)sz>(uint64_t)len-32||n>sz/8||n>100000)goto done;
  for(uint32_t i=0;i<n;i++){
    if(left<8||fread(c,1,8,f)!=8)goto done;
    uint32_t type=le(c),size=le(c+4);
    if(size<8||size>left||(size&7))goto done;
    if(type==0x32){
      if(got++||size<24||fread(c+8,1,16,f)!=16||le(c+8)!=2||le(c+20)>(size-24)/8)goto done;
      out->platform=le(c+8);out->minos=le(c+12);out->sdk=le(c+16);
      if(fseek(f,(long)(size-24),SEEK_CUR))goto done;
    }else if(type==0x1d){
      if(signature++||size<16||fread(c+8,1,8,f)!=8||!le(c+12)||le(c+8)<32+((uint64_t)sz)||((uint64_t)le(c+8)+le(c+12)>(uint64_t)len))goto done;
      out->has_signature=1;
      if(fseek(f,(long)(size-16),SEEK_CUR))goto done;
    }else if(fseek(f,(long)(size-8),SEEK_CUR))goto done;
    left-=size;
  }
  if(!left&&got==1&&out->has_signature&&out->minos&&out->sdk>=out->minos)rc=0;
done:
  fclose(f);if(rc)memset(out,0,sizeof(*out));return rc;
}
