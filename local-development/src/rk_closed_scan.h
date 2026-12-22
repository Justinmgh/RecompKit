#pragma once
#include <stddef.h>
#include <string.h>
// Strict lexical subset: false negatives are intentional. Never interpret C++
// generally; reject inputs outside these simple, project-local directives.
typedef int (*RKClosedInclude)(const char *,size_t,void *);
static inline int RKCIdentStart(unsigned char c){return (c>='a'&&c<='z')||(c>='A'&&c<='Z')||c=='_';}
static inline int RKCIdent(unsigned char c){return RKCIdentStart(c)||(c>='0'&&c<='9');}
static inline void RKCSpace(const char **p,const char *end){while(*p<end&&(**p==' '||**p=='\t'))++*p;}
static inline int RKCWord(const char **p,const char *end,const char *word){
    size_t n=strlen(word);if((size_t)(end-*p)<n||memcmp(*p,word,n))return 0;
    if((size_t)(end-*p)>n&&RKCIdent((unsigned char)(*p)[n]))return 0;
    *p+=n;return 1;
}
static inline int RKCName(const char **p,const char *end){
    if(*p>=end||!RKCIdentStart((unsigned char)**p))return 0;
    while(*p<end&&RKCIdent((unsigned char)**p))++*p;
    return 1;
}
static inline int RKCNumber(const char **p,const char *end){
    // Plain decimal only; no macro aliases, escapes, token-pasting, or expressions.
    if(*p>=end||**p<'0'||**p>'9')return 0;
    while(*p<end&&**p>='0'&&**p<='9')++*p;
    return 1;
}
static inline int RKClosedScan(const char *data,size_t size,RKClosedInclude visit,void *ctx){
    if(!data||!size||size>1024*1024)return 0;
    // Ban lexical transformations, volatile/builtin identifiers and raw escapes.
    for(size_t i=0;i<size;i++){
        unsigned char c=(unsigned char)data[i];
        if((c<32&&c!='\n'&&c!='\t'&&c!='\r')||c>126||c=='\\'||c=='%'||c=='?'||c=='$')return 0;
        if(c=='\r'&&(i+1==size||data[i+1]!='\n'))return 0;
        if(c=='_'&&((i+1<size&&data[i+1]=='_')||(size-i>=7&&!memcmp(data+i,"_Pragma",7))))return 0;
    }
    const char *p=data,*end=data+size;
    while(p<end){
        const char *line=p,*stop=memchr(p,'\n',(size_t)(end-p));
        if(!stop)stop=end;
        p=stop<end?stop+1:end;
        if(stop>line&&stop[-1]=='\r')stop--;
        RKCSpace(&line,stop);
        if(line==stop)continue;
        if(*line!='#'){if(memchr(line,'#',(size_t)(stop-line)))return 0;continue;}
        line++;RKCSpace(&line,stop);
        if(RKCWord(&line,stop,"include")){
            RKCSpace(&line,stop);if(line==stop||*line++!='"')return 0;
            const char *start=line;
            while(line<stop&&(RKCIdent((unsigned char)*line)||*line=='.'||*line=='-'))line++;
            size_t n=(size_t)(line-start);
            if(!n||n>128||(n==1&&start[0]=='.')||(n==2&&start[0]=='.'&&start[1]=='.')||line==stop||*line++!='"')return 0;
            RKCSpace(&line,stop);if(line!=stop||!visit||visit(start,n,ctx))return 0;
        }else if(RKCWord(&line,stop,"pragma")){
            RKCSpace(&line,stop);if(!RKCWord(&line,stop,"once"))return 0;
        }else if(RKCWord(&line,stop,"define")){
            RKCSpace(&line,stop);if(!RKCName(&line,stop)||line==stop||(*line!=' '&&*line!='\t'))return 0;
            RKCSpace(&line,stop);if(!RKCNumber(&line,stop))return 0;
        }else if(RKCWord(&line,stop,"ifndef")||RKCWord(&line,stop,"ifdef")){
            RKCSpace(&line,stop);if(!RKCName(&line,stop))return 0;
        }else if(RKCWord(&line,stop,"endif")||RKCWord(&line,stop,"else")){
            // Only whitespace permitted.
        }else if(RKCWord(&line,stop,"error")){
            // A live #error fails actual preprocessing; cannot populate cache.
            if(memchr(line,'#',(size_t)(stop-line)))return 0;
            line=stop;
        }else return 0;
        RKCSpace(&line,stop);if(line!=stop)return 0;
    }
    return 1;
}
