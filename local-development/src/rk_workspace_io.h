#pragma once
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include <stdio.h>
#define RK_EDIT_LIMIT (1024u*1024u)
enum { RK_EDIT_OK=0, RK_EDIT_INVALID=1, RK_EDIT_CONFLICT=2, RK_EDIT_IO=3 };
static inline int RKEditPathAllowed(const char *p){
    if(!p||!*p||strlen(p)>512||*p=='/')return 0;
    const char *start=p;
    for(const char *q=p;;q++){
        unsigned char c=(unsigned char)*q;
        if(!c||c=='/'){
            size_t n=(size_t)(q-start);
            if(!n||*start=='.'||n>255)return 0;
            if(!c)break;
            start=q+1;
        }else if(c<32||c==127||c=='\\'||c==':')return 0;
    }
    const char *name=strrchr(p,'/');name=name?name+1:p;
    if(!strcasecmp(name,"portable.lock.json")||!strcasecmp(name,"update-plan.json")||!strcasecmp(name,"selfhost.lock.json"))return 0;
    const char *ext=strrchr(name,'.');
    if(!ext)return 0;
    const char *allowed[]={".c",".cc",".cpp",".cxx",".h",".hh",".hpp",".hxx",".m",".mm",".txt",".md",".json",".cmake",".in",".metal",".glsl",".vert",".frag"};
    for(size_t i=0;i<sizeof(allowed)/sizeof(allowed[0]);i++)if(!strcasecmp(ext,allowed[i]))return 1;
    return 0;
}
// Walk beneath a verified real project with descriptor-relative, no-follow opens.
static inline int RKEditParent(const char *root,const char *relative,char name[256]){
    if(!RKEditPathAllowed(relative))return -1;
    int fd=open(root,O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
    if(fd<0)return -1;
    char path[513];strcpy(path,relative);char *s=path,*next;
    while((next=strchr(s,'/'))){
        *next=0;int child=openat(fd,s,O_RDONLY|O_DIRECTORY|O_NOFOLLOW);
        close(fd);if(child<0)return -1;fd=child;s=next+1;
    }
    strcpy(name,s);return fd;
}
static inline int RKEditReadAt(int fd,const char *name,unsigned char *out,size_t cap,size_t *size,struct stat *info){
    int f=openat(fd,name,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(f<0)return RK_EDIT_INVALID;
    struct stat st;int rc=RK_EDIT_INVALID;
    if(fstat(f,&st)==0&&S_ISREG(st.st_mode)&&st.st_size>=0&&(uint64_t)st.st_size<=cap){
        size_t used=0;rc=RK_EDIT_IO;
        while(used<(size_t)st.st_size){
            ssize_t n=read(f,out+used,(size_t)st.st_size-used);
            if(n<0&&errno==EINTR)continue;
            if(n<=0)break;
            used+=(size_t)n;
        }
        unsigned char extra;
        ssize_t end;do{end=read(f,&extra,1);}while(end<0&&errno==EINTR);
        if(used==(size_t)st.st_size&&end==0){*size=used;if(info)*info=st;rc=RK_EDIT_OK;}
    }
    close(f);return rc;
}
static inline int RKEditRead(const char *root,const char *relative,unsigned char *out,size_t cap,size_t *size){
    if(cap>RK_EDIT_LIMIT)return RK_EDIT_INVALID;
    char name[256];int fd=RKEditParent(root,relative,name);
    if(fd<0)return RK_EDIT_INVALID;
    int rc=RKEditReadAt(fd,name,out,cap,size,NULL);close(fd);return rc;
}
static inline int RKEditSame(int fd,const char *name,const unsigned char *old,size_t oldSize,struct stat *info){
    unsigned char *data=malloc(RK_EDIT_LIMIT);
    if(!data)return RK_EDIT_IO;
    size_t n=0;int rc=RKEditReadAt(fd,name,data,RK_EDIT_LIMIT,&n,info);
    if(rc==RK_EDIT_OK&&(n!=oldSize||(n&&memcmp(data,old,n))))rc=RK_EDIT_CONFLICT;
    free(data);return rc;
}
// Snapshot check + same-directory atomic replacement. No unconditional overwrite.
// Cooperating Files edits are additionally serialized by the UIKit coordinator.
static inline int RKEditSave(const char *root,const char *relative,const unsigned char *old,size_t oldSize,
                             const unsigned char *fresh,size_t freshSize,const char *token){
    if(oldSize>RK_EDIT_LIMIT||freshSize>RK_EDIT_LIMIT||!token||strlen(token)!=36||strspn(token,"0123456789abcdefABCDEF-")!=36)return RK_EDIT_INVALID;
    char name[256];int fd=RKEditParent(root,relative,name);
    if(fd<0)return RK_EDIT_INVALID;
    struct stat info;int rc=RKEditSame(fd,name,old,oldSize,&info);
    if(rc!=RK_EDIT_OK){close(fd);return rc;}
    char temp[64];snprintf(temp,sizeof(temp),".rk-edit-%s",token);
    int f=openat(fd,temp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
    if(f<0){close(fd);return RK_EDIT_IO;}
    size_t done=0;rc=RK_EDIT_IO;
    while(done<freshSize){
        ssize_t n=write(f,fresh+done,freshSize-done);
        if(n<0&&errno==EINTR)continue;
        if(n<=0)break;
        done+=(size_t)n;
    }
    int ok=done==freshSize&&fchmod(f,info.st_mode&0777)==0&&fsync(f)==0;
    if(close(f)!=0)ok=0;
    if(ok){
        struct stat last;
        rc=RKEditSame(fd,name,old,oldSize,&last);
        if(rc==RK_EDIT_OK&&(last.st_dev!=info.st_dev||last.st_ino!=info.st_ino))rc=RK_EDIT_CONFLICT;
        if(rc==RK_EDIT_OK&&renameat(fd,temp,fd,name)!=0)rc=RK_EDIT_IO;
    }
    if(rc!=RK_EDIT_OK)unlinkat(fd,temp,0);
    close(fd);return rc;
}
static inline int RKEditCreate(const char *root,const char *relative){
    char name[256];int fd=RKEditParent(root,relative,name);
    if(fd<0)return RK_EDIT_INVALID;
    int f=openat(fd,name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
    if(f<0){int rc=errno==EEXIST?RK_EDIT_CONFLICT:RK_EDIT_IO;close(fd);return rc;}
    int rc=close(f)==0?RK_EDIT_OK:RK_EDIT_IO;close(fd);return rc;
}
static inline int RKEditPublishNew(const char *root,const char *relative,const unsigned char *data,size_t size,const char *token){
    if(size>RK_EDIT_LIMIT||!token||strlen(token)!=36||strspn(token,"0123456789abcdefABCDEF-")!=36)return RK_EDIT_INVALID;
    char name[256];int fd=RKEditParent(root,relative,name);
    if(fd<0)return RK_EDIT_INVALID;
    char temp[64];snprintf(temp,sizeof(temp),".rk-gen-%s",token);
    int f=openat(fd,temp,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
    if(f<0){close(fd);return RK_EDIT_IO;}
    size_t done=0;int rc=RK_EDIT_IO;
    while(done<size){
        ssize_t n=write(f,data+done,size-done);
        if(n<0&&errno==EINTR)continue;
        if(n<=0)break;
        done+=(size_t)n;
    }
    int ok=done==size&&fsync(f)==0;
    if(close(f)!=0)ok=0;
    if(ok){
        if(linkat(fd,temp,fd,name,0)==0)rc=RK_EDIT_OK;
        else if(errno==EEXIST)rc=RK_EDIT_CONFLICT;
    }
    unlinkat(fd,temp,0);close(fd);return rc;
}
