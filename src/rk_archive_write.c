#define _POSIX_C_SOURCE 200809L
#include "rk_archive_write.h"
#include "rk_archive.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/stat.h>

#define MAX_MEMBERS 512u
#define MAX_BYTES (512u*1024u*1024u)
#define MAX_NAMES (16u*1024u*1024u)
#define MAX_SYMBOLS 1000000u

typedef struct {uint32_t size,header_offset;} Member;
typedef struct {uint32_t member,string_offset;} Symbol;
typedef struct {Symbol *symbols;size_t ns,cs;char *names;size_t nn,cn;} Table;
static uint32_t u32(const unsigned char *p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
static int wr(FILE *f,const void *p,size_t n){return n&&fwrite(p,1,n,f)!=n?-1:0;}
static int word(FILE *f,uint32_t v){unsigned char p[4]={v&255,(v>>8)&255,(v>>16)&255,v>>24};return wr(f,p,4);}
static int at(FILE *f,uint32_t off,void *p,size_t n){return fseek(f,(long)off,SEEK_SET)||(n&&fread(p,1,n,f)!=n);}
static uint32_t pad8(uint32_t n){return (8-(n&7))&7;}
static int zeros(FILE *f,uint32_t n){unsigned char z[16]={0};while(n){size_t k=n<sizeof(z)?n:sizeof(z);if(wr(f,z,k))return -1;n-=(uint32_t)k;}return 0;}
static int size_of(FILE *f,uint32_t *size){struct stat s;if(fstat(fileno(f),&s)||!S_ISREG(s.st_mode)||s.st_size<32||s.st_size>MAX_BYTES)return -1;*size=(uint32_t)s.st_size;return 0;}
static int append(Table *t,uint32_t member,const char *name,size_t n){
    if(t->ns>=MAX_SYMBOLS||n==0||n>=MAX_NAMES||n+1>MAX_NAMES-t->nn)return -1;
    if(t->ns==t->cs){size_t c=t->cs?t->cs*2:64;if(c>MAX_SYMBOLS)c=MAX_SYMBOLS;Symbol *p=realloc(t->symbols,c*sizeof(*p));if(!p)return -1;t->symbols=p;t->cs=c;}
    if(t->nn+n+1>t->cn){size_t c=t->cn?t->cn:1024;while(c<t->nn+n+1)c*=2;char *p=realloc(t->names,c);if(!p)return -1;t->names=p;t->cn=c;}
    t->symbols[t->ns++]=(Symbol){member,(uint32_t)t->nn};memcpy(t->names+t->nn,name,n+1);t->nn+=n+1;return 0;
}
static int scan(FILE *f,uint32_t size,uint32_t member,Table *t){
    unsigned char h[32],c[24];uint32_t symoff=0,nsyms=0,stroff=0,strsize=0;int found=0,platform=0;
    if(at(f,0,h,sizeof(h))||u32(h)!=0xfeedfacf||u32(h+4)!=0x0100000c||u32(h+12)!=1)return -1;
    uint32_t ncmd=u32(h+16),cmdsize=u32(h+20),pos=32,left=cmdsize;
    if(cmdsize>size-32||ncmd>cmdsize/8||ncmd>100000)return -1;
    for(uint32_t i=0;i<ncmd;i++){
        if(left<8||at(f,pos,c,8))return -1;
        uint32_t type=u32(c),len=u32(c+4);
        if(len<8||len>left||(len&7))return -1;
        if(type==2){if(len!=24||found||at(f,pos,c,24))return -1;found=1;symoff=u32(c+8);nsyms=u32(c+12);stroff=u32(c+16);strsize=u32(c+20);}
        else if(type==0x32){if(len<24||platform||at(f,pos,c,24)||u32(c+8)!=2||u32(c+20)>(len-24)/8)return -1;platform=1;}
        else if(type==0x25){if(len<16||platform)return -1;platform=1;}
        else if(type==0x24||type==0x2f||type==0x30)return -1;
        pos+=len;left-=len;
    }
    if(left||!platform)return -1;
    if(!found)return 0; /* Symbol-free objects may omit LC_SYMTAB. */
    if(nsyms>MAX_SYMBOLS||strsize>MAX_NAMES)return -1;
    uint64_t symsize=(uint64_t)nsyms*16;
    if((symoff<pos&&(symsize||symoff))||(stroff<pos&&(strsize||stroff))||symoff>size||stroff>size||symsize>size-symoff||strsize>size-stroff||
       (symsize&&strsize&&symoff<(uint64_t)stroff+strsize&&stroff<(uint64_t)symoff+symsize))return -1;
    if(!nsyms)return 0;
    if(!strsize)return -1;
    unsigned char *syms=malloc((size_t)symsize);char *str=malloc(strsize);int rc=-1;
    if(!syms||!str||at(f,symoff,syms,(size_t)symsize)||at(f,stroff,str,strsize))goto out;
    /* Any offset before or at the last NUL has a terminator. This avoids
       scanning long names repeatedly for non-indexed symbols. */
    size_t terminated=strsize;
    while(terminated&&str[terminated-1])terminated--;
    for(uint32_t i=0;i<nsyms;i++){
        const unsigned char *s=syms+16u*i;unsigned type=s[4],kind=type&0x0e;
        uint32_t off=u32(s);
        if(off>=terminated)goto out;
        if(!(type&0xe0)&&kind==0x0a){ /* N_INDR: n_value is a string-table offset. */
            uint64_t target=(uint64_t)u32(s+8)|((uint64_t)u32(s+12)<<32);
            if(target>=terminated||!str[target])goto out;
        }
        if((type&0xe0)||!(type&1))continue; /* debugging/local */
        if(kind==0&&!u32(s+8)&&!u32(s+12))continue; /* undefined, not common */
        if(kind!=0&&kind!=2&&kind!=0x0a&&kind!=0x0e)continue;
        if(!off)goto out;
        const char *end=memchr(str+off,0,strsize-off);if(!end||end==str+off||append(t,member,str+off,(size_t)(end-(str+off))))goto out;
    }
    rc=0;
out: free(syms);free(str);return rc;
}
/* Every header starts aligned, and name data begins at header + 60. */
static uint32_t name_size(const char *name){uint32_t n=(uint32_t)strlen(name);return n+pad8(60+n);}
static int header(FILE *out,const char *name,uint32_t data){
    uint32_t n=name_size(name);char prefix[16],line[61];
    if(snprintf(prefix,sizeof(prefix),"#1/%u",n)<0)return -1;
    if(snprintf(line,sizeof(line),"%-16s%-12u%-6u%-6u%-8o%-10u`\n",prefix,0u,0u,0u,0644u,n+data)!=60)return -1;
    return wr(out,line,60)||wr(out,name,strlen(name))||zeros(out,n-(uint32_t)strlen(name))?-1:0;
}
static void member_name(char *name,size_t n,size_t i){snprintf(name,n,"member-%04zu.o",i);}
int rk_archive_write(const char *output,const char *const *paths,size_t count){
    if(!output||!paths||!count||count>MAX_MEMBERS)return -1;
    Member *members=calloc(count,sizeof(*members));Table t={0};int rc=-1,created=0;FILE *out=NULL;
    if(!members)return -1;
    for(size_t i=0;i<count;i++){
        if(!paths[i])goto done;
        FILE *in=fopen(paths[i],"rb");if(!in)goto done;
        int bad=size_of(in,&members[i].size)||scan(in,members[i].size,(uint32_t)i,&t);if(fclose(in)||bad)goto done;
    }
    uint32_t table_bytes=(uint32_t)(8+t.ns*8+t.nn),table_pad=pad8(table_bytes);
    uint64_t pos=8+60+name_size("__.SYMDEF")+table_bytes+table_pad;
    for(size_t i=0;i<count;i++){
        char name[32];member_name(name,sizeof(name),i);
        if(pos>MAX_BYTES)goto done;
        members[i].header_offset=(uint32_t)pos;
        pos+=60+name_size(name)+(uint64_t)members[i].size+pad8(members[i].size);
    }
    if(pos>MAX_BYTES)goto done;
    int fd=open(output,O_WRONLY|O_CREAT|O_EXCL,0600);if(fd<0)goto done;created=1;
    out=fdopen(fd,"wb");if(!out){close(fd);goto done;}
    if(wr(out,"!<arch>\n",8)||header(out,"__.SYMDEF",table_bytes+table_pad)||word(out,(uint32_t)(t.ns*8)))goto done;
    for(size_t i=0;i<t.ns;i++)if(word(out,t.symbols[i].string_offset)||word(out,members[t.symbols[i].member].header_offset))goto done;
    if(word(out,(uint32_t)t.nn)||wr(out,t.names,t.nn)||zeros(out,table_pad))goto done;
    for(size_t i=0;i<count;i++){
        char name[32];member_name(name,sizeof(name),i);uint32_t size=members[i].size,pad=pad8(size);
        if(header(out,name,size+pad))goto done;
        FILE *in=fopen(paths[i],"rb");if(!in)goto done;
        unsigned char buf[65536];uint32_t remaining=size;int bad=0;
        while(remaining){size_t n=remaining<sizeof(buf)?remaining:sizeof(buf);if(fread(buf,1,n,in)!=n||wr(out,buf,n)){bad=1;break;}remaining-=(uint32_t)n;}
        if(!bad&&(fgetc(in)!=EOF||ferror(in)))bad=1;
        if(fclose(in)||bad||zeros(out,pad))goto done;
    }
    if(fclose(out)){out=NULL;goto done;}out=NULL;
    unsigned checked=0;if(rk_archive_check(output,&checked)||checked!=count)goto done;
    rc=0;
done:
    if(out)fclose(out);
    if(rc&&created)unlink(output);
    free(members);free(t.symbols);free(t.names);return rc;
}
