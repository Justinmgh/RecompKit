#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

// Bounded parser for Clang's single-target Make depfile emitted with
// -MD -MF <path> -MT rk-input, without -MP. Inventory only, never a cache gate.
typedef int (*RKDepfileVisitor)(const char *,size_t,void *);
static inline int RKParseDepfile(const char *data,size_t size,RKDepfileVisitor visit,void *context){
    static const char prefix[]="rk-input:";
    if(!data||!visit||size<sizeof(prefix)-1||size>1024*1024||
       memcmp(data,prefix,sizeof(prefix)-1))return -1;
    char token[4096];size_t used=0,count=0;
    for(size_t i=sizeof(prefix)-1;i<=size;i++){
        unsigned char c=i==size?' ':(unsigned char)data[i];
        if(c=='\\'){
            if(++i>=size)return -1;
            c=(unsigned char)data[i];
            if(c=='\r'&&i+1<size&&data[i+1]=='\n'){i++;c='\n';}
            if(c=='\n'){
                if(used){if(++count>8192||visit(token,used,context))return -1;used=0;}
                continue;
            }
            if(c!=' '&&c!='\t'&&c!='#'&&c!='\\'&&c!=':')return -1;
        }else if(c=='$'){
            if(++i>=size||data[i]!='$')return -1;
        }else if(c==' '||c=='\t'||c=='\n'||c=='\r'){
            if(used){if(++count>8192||visit(token,used,context))return -1;used=0;}
            continue;
        }else if(c==':'||c=='#'||c<32||c==127){
            return -1;
        }
        if(used==sizeof(token))return -1;
        token[used++]=(char)c;
    }
    return count?(int)count:-1;
}
