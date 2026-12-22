#pragma once
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
// Portable, bounded @VAR@ expansion. Values are not recursively expanded.
// Native uses UTF-8 bytes and supplies case-sensitive identifiers.
typedef struct {const char *name;const char *value;} RKConfigureVar;
static inline int RKVarFirst(unsigned char c){return (c>='A'&&c<='Z')||(c>='a'&&c<='z')||c=='_';}
static inline int RKVarNext(unsigned char c){return RKVarFirst(c)||(c>='0'&&c<='9');}
static inline const char *RKConfigureLookup(const RKConfigureVar *vars,size_t count,const char *name,size_t n){
    for(size_t i=0;i<count;i++)if(strlen(vars[i].name)==n&&!memcmp(vars[i].name,name,n))return vars[i].value;
    return NULL;
}
static inline int RKConfigureAppend(char *out,size_t cap,size_t *used,const char *part,size_t n){
    if(n>cap-*used)return -1;
    memcpy(out+*used,part,n);*used+=n;return 0;
}
static inline int RKConfigureExpand(const char *input,size_t length,const RKConfigureVar *vars,size_t count,char *out,size_t cap,size_t *used){
    for(size_t i=0;i<length;){
        if(input[i]=='@'&&i+1<length&&RKVarFirst((unsigned char)input[i+1])){
            size_t end=i+2;while(end<length&&RKVarNext((unsigned char)input[end]))end++;
            if(end<length&&input[end]=='@'){
                const char *value=RKConfigureLookup(vars,count,input+i+1,end-i-1);
                if(!value||RKConfigureAppend(out,cap,used,value,strlen(value)))return -1;
                i=end+1;continue;
            }
        }
        if(RKConfigureAppend(out,cap,used,input+i++,1))return -1;
    }
    return 0;
}
// Accept @ONLY templates and #cmakedefine; refuse #cmakedefine01 and
// ${VAR} substitutions rather than silently changing CMake semantics.
static inline int RKConfigureRender(const char *input,size_t length,const RKConfigureVar *vars,size_t count,char *out,size_t cap,size_t *size){
    if(!input||!out||!size||count>128||length>1024*1024||cap>1024*1024||memchr(input,0,length))return -1;
    for(size_t i=0;i<count;i++){
        size_t n=strlen(vars[i].name);
        if(!n||n>128||!RKVarFirst((unsigned char)vars[i].name[0])||strlen(vars[i].value)>4096)return -1;
        for(size_t j=1;j<n;j++)if(!RKVarNext((unsigned char)vars[i].name[j]))return -1;
        for(size_t j=0;j<i;j++)if(!strcmp(vars[i].name,vars[j].name))return -1;
    }
    size_t used=0;
    for(size_t pos=0;pos<length;){
        size_t end=pos;while(end<length&&input[end]!='\n')end++;
        size_t n=end-pos;if(end<length&&n&&input[pos+n-1]=='\r')n--;
        const char *line=input+pos;
        for(size_t j=0;j+1<n;j++)if(line[j]=='$'&&line[j+1]=='{')return -1;
        const char *prefix="#cmakedefine";size_t plen=strlen(prefix);
        if(n>=plen&&!memcmp(line,prefix,plen)){
            size_t at=plen;
            if(at>=n||(line[at]!=' '&&line[at]!='\t'))return -1;
            while(at<n&&(line[at]==' '||line[at]=='\t'))at++;
            size_t start=at;if(at>=n||!RKVarFirst((unsigned char)line[at]))return -1;
            while(at<n&&RKVarNext((unsigned char)line[at]))at++;
            const char *v=RKConfigureLookup(vars,count,line+start,at-start);
            if(!v||!*v||!strcmp(v,"0")){
                if(RKConfigureAppend(out,cap,&used,"/* #undef ",10)||RKConfigureAppend(out,cap,&used,line+start,at-start)||RKConfigureAppend(out,cap,&used," */",3))return -1;
            }else{
                if(RKConfigureAppend(out,cap,&used,"#define ",8)||RKConfigureAppend(out,cap,&used,line+start,at-start))return -1;
                while(at<n&&(line[at]==' '||line[at]=='\t'))at++;
                while(n>at&&(line[n-1]==' '||line[n-1]=='\t'))n--;
                if(at<n&&(RKConfigureAppend(out,cap,&used," ",1)||RKConfigureExpand(line+at,n-at,vars,count,out,cap,&used)))return -1;
            }
        }else if(RKConfigureExpand(line,n,vars,count,out,cap,&used))return -1;
        if(end<length&&RKConfigureAppend(out,cap,&used,"\n",1))return -1;
        pos=end+(end<length);
    }
    *size=used;return 0;
}
