#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

// Small, trusted workflow ZIPs only. No ZIP64, encryption, or multi-volume.
// A visitor receives a validated safe path and CRC-checked uncompressed bytes.
typedef int (*RKZipImportVisitor)(const char *,size_t,const unsigned char *,size_t,int,void *);
static inline uint16_t RKZI16(const unsigned char *p){return (uint16_t)p[0]|((uint16_t)p[1]<<8);}
static inline uint32_t RKZI32(const unsigned char *p){return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);}
static inline int RKZIPath(const unsigned char *p,size_t n,int *dir){
    if(!n||n>240||p[0]=='/')return -1;
    *dir=p[n-1]=='/';
    size_t end=n-(*dir!=0),begin=0,parts=0;
    for(size_t i=0;i<=end;i++){
        if(i==end||p[i]=='/'){
            size_t len=i-begin;
            if(!len||++parts>16||(len==1&&p[begin]=='.')||
               (len==2&&p[begin]=='.'&&p[begin+1]=='.'))return -1;
            begin=i+1;
        }else{
            unsigned char c=p[i];
            if(c<32||c>=127||c=='\\'||c==':'||c=='*'||c=='?'||c=='"'||c=='<'||c=='>'||c=='|')return -1;
        }
    }
    return 0;
}
static inline int RKZINameEqual(const unsigned char *a,size_t an,const unsigned char *b,size_t bn){
    if(an!=bn)return 0;
    for(size_t i=0;i<an;i++){
        unsigned char x=a[i],y=b[i];
        if(x>='A'&&x<='Z')x=(unsigned char)(x-'A'+'a');
        if(y>='A'&&y<='Z')y=(unsigned char)(y-'A'+'a');
        if(x!=y)return 0;
    }
    return 1;
}
static inline int RKZipImport(const unsigned char *data,size_t size,RKZipImportVisitor visit,void *context){
    const size_t maxZip=16u*1024u*1024u,maxTotal=64u*1024u*1024u,maxFile=8u*1024u*1024u;
    if(!data||!visit||size<22||size>maxZip)return -1;
    size_t eocd=size-22,lower=eocd>65535?eocd-65535:0;
    for(;;){
        if(RKZI32(data+eocd)==0x06054b50u&&RKZI16(data+eocd+20)==size-eocd-22)break;
        if(eocd==lower)return -1;
        eocd--;
    }
    const unsigned char *e=data+eocd;
    uint16_t entries=RKZI16(e+10);
    if(RKZI16(e+4)||RKZI16(e+6)||RKZI16(e+8)!=entries||!entries||entries>2048)return -1;
    size_t central=RKZI32(e+16),centralSize=RKZI32(e+12);
    if(central>eocd||centralSize!=eocd-central)return -1;
    size_t pos=central,total=0;
    // Keep local record intervals disjoint; this also rejects duplicated local headers.
    size_t starts[2048],ends[2048],nameOffsets[2048],nameLengths[2048];
    for(unsigned i=0;i<entries;i++){
        if(eocd-pos<46||RKZI32(data+pos)!=0x02014b50u)return -1;
        const unsigned char *c=data+pos;
        unsigned flags=RKZI16(c+8),method=RKZI16(c+10);
        uint32_t crc=RKZI32(c+16),packed=RKZI32(c+20),unpacked=RKZI32(c+24);
        size_t nn=RKZI16(c+28),extra=RKZI16(c+30),comment=RKZI16(c+32),local=RKZI32(c+42);
        if(nn+extra+comment>eocd-pos-46||RKZI16(c+34)||(flags&~0x0800u)||
           (method!=0&&method!=8)||unpacked>maxFile||unpacked>maxTotal-total)return -1;
        const unsigned char *name=c+46;
        int directory=0;
        if(RKZIPath(name,nn,&directory))return -1;
        size_t comparable=nn-(directory!=0);
        for(unsigned j=0;j<i;j++)
            if(RKZINameEqual(name,comparable,data+nameOffsets[j],nameLengths[j]))return -1;
        nameOffsets[i]=pos+46;nameLengths[i]=comparable;
        unsigned mode=(RKZI32(c+38)>>16)&0170000u;
        if(mode&&mode!=(directory?0040000u:0100000u))return -1;
        if(directory&&(unpacked||packed||method))return -1;
        if(local>central||central-local<30||RKZI32(data+local)!=0x04034b50u)return -1;
        const unsigned char *l=data+local;
        size_t ln=RKZI16(l+26),le=RKZI16(l+28);
        if(RKZI16(l+6)!=flags||RKZI16(l+8)!=method||RKZI32(l+14)!=crc||
           RKZI32(l+18)!=packed||RKZI32(l+22)!=unpacked||ln!=nn||
           ln+le>central-local-30||memcmp(l+30,name,nn))return -1;
        size_t payload=local+30+ln+le;
        if(packed>central-payload)return -1;
        size_t end=payload+packed;
        for(unsigned j=0;j<i;j++)if(local<ends[j]&&starts[j]<end)return -1;
        starts[i]=local;ends[i]=end;
        const unsigned char *bytes=data+payload;
        unsigned char *allocated=NULL;
        if(method==0){if(packed!=unpacked)return -1;}
        else{
            allocated=malloc(unpacked?unpacked:1);
            if(!allocated)return -1;
            z_stream stream={0};
            stream.next_in=(Bytef *)bytes;stream.avail_in=packed;
            stream.next_out=allocated;stream.avail_out=unpacked?unpacked:1;
            if(inflateInit2(&stream,-MAX_WBITS)!=Z_OK){free(allocated);return -1;}
            int status=inflate(&stream,Z_FINISH);
            int ok=status==Z_STREAM_END&&stream.total_in==packed&&stream.total_out==unpacked;
            inflateEnd(&stream);
            if(!ok){free(allocated);return -1;}
            bytes=allocated;
        }
        int error=crc32(0,bytes,unpacked)!=crc||visit((const char *)name,nn,bytes,unpacked,directory,context);
        free(allocated);
        if(error)return -1;
        total+=unpacked;
        pos+=46+nn+extra+comment;
    }
    return pos==eocd?0:-1;
}

// A verified target takes precedence over any old base. Never pick an
// ambiguous base, and never treat a manifest-only match as an applied update.
enum RKUpdateChoice { RKUpdateMissing, RKUpdateApply, RKUpdateAlready,
                      RKUpdateAmbiguous, RKUpdateConflict };
static inline enum RKUpdateChoice RKChooseUpdate(unsigned bases, unsigned targets,
                                                unsigned conflicts){
    if(targets)return RKUpdateAlready;
    if(conflicts)return RKUpdateConflict;
    if(bases>1)return RKUpdateAmbiguous;
    return bases==1?RKUpdateApply:RKUpdateMissing;
}

#ifdef __OBJC__
// Foundation adapter; included after rk_update.h in main.m.
static int RKZipExtractVisitor(const char *rawName,size_t nameLength,const unsigned char *bytes,
                              size_t length,int directory,void *context){
    NSDictionary *state=(__bridge NSDictionary *)context;
    NSURL *root=state[@"root"];NSMutableSet *seen=state[@"seen"];
    NSString *name=[[NSString alloc] initWithBytes:rawName length:nameLength encoding:NSASCIIStringEncoding];
    if(!name)return -1;
    if(directory)name=[name substringToIndex:name.length-1];
    NSString *key=name.lowercaseString;
    if([seen containsObject:key])return -1;
    [seen addObject:key];
    NSURL *path=[root URLByAppendingPathComponent:name isDirectory:directory];
    NSFileManager *fm=NSFileManager.defaultManager;
    if(directory){
        if(RKImportRealDirectory(path))return 0;
        return RKImportAbsent(path)&&[fm createDirectoryAtURL:path withIntermediateDirectories:YES attributes:nil error:NULL]?0:-1;
    }
    NSURL *parent=path.URLByDeletingLastPathComponent;
    if(![fm createDirectoryAtURL:parent withIntermediateDirectories:YES attributes:nil error:NULL]||
       !RKImportRealDirectory(parent)||!RKImportAbsent(path))return -1;
    NSData *file=[NSData dataWithBytes:bytes length:length];
    return [file writeToURL:path options:NSDataWritingWithoutOverwriting error:NULL]?0:-1;
}
static NSURL *RKZipProjectRoot(NSURL *root){
    if(RKProjectChild(root,@"recompkit.json",NO))return root;
    NSArray *children=[NSFileManager.defaultManager contentsOfDirectoryAtURL:root includingPropertiesForKeys:nil options:0 error:NULL];
    if(children.count!=1)return nil;
    NSURL *child=children.firstObject;
    return RKImportRealDirectory(child)&&RKProjectChild(child,@"recompkit.json",NO)?child:nil;
}
// Validate the incoming payload before recognizing either an old or new project.
static BOOL RKVerifyUpdatePayload(NSURL *update,NSDictionary *plan){
    if(![plan[@"format"] isEqual:@"recompkit-update-v1"]||
       !RKImportMatch(plan[@"base_manifest_sha256"],@"\\A[0-9a-f]{64}\\z",64))return NO;
    NSDictionary *manifest=RKImportJSON(update,@"recompkit.json");
    if(!manifest||!RKImportHash(RKProjectChild(update,@"recompkit.json",NO),plan[@"manifest_sha256"]))return NO;
    NSString *build=manifest[@"build"];
    if(!RKSelfHostManifestIdentity(manifest))return NO;
    if(plan[@"base_build"]&&(!RKImportMatch(plan[@"base_build"],@"\\A[1-9][0-9]{0,8}\\z",9)||
       [plan[@"base_build"] integerValue]>=build.integerValue))return NO;
    NSArray *files=plan[@"files"];
    if(![files isKindOfClass:NSArray.class]||!files.count||files.count>64)return NO;
    NSMutableSet *seen=[NSMutableSet set];
    for(id entry in files){
        if(![entry isKindOfClass:NSDictionary.class])return NO;
        NSString *relative=entry[@"path"];
        if(!RKImportMatch(relative,@"\\Asrc/[A-Za-z0-9_][A-Za-z0-9_.-]*[.](?:h|hpp|c|cc|cpp|m|mm)\\z",128)||
           [seen containsObject:relative.lowercaseString]||
           (entry[@"base_sha256"]!=NSNull.null&&!RKImportMatch(entry[@"base_sha256"],@"\\A[0-9a-f]{64}\\z",64)))return NO;
        [seen addObject:relative.lowercaseString];
        NSURL *payload=RKProjectChild(update,[@"replace-src/" stringByAppendingString:relative.lastPathComponent],NO);
        NSNumber *size=nil;
        if(!payload||![payload getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||
           !size.unsignedLongLongValue||size.unsignedLongLongValue>4*1024*1024||
           !RKImportHash(payload,entry[@"sha256"]))return NO;
    }
    return YES;
}
static BOOL RKUpdateSourcesMatch(NSURL *root,NSArray *files,BOOL target){
    for(NSDictionary *entry in files){
        NSString *relative=entry[@"path"];
        id expected=entry[target?@"sha256":@"base_sha256"];
        if(expected==NSNull.null){
            if(!RKImportBaseFile(root,relative,expected))return NO;
        }else{
            NSURL *file=RKProjectChild(root,relative,NO);
            NSNumber *size=nil;
            if(!file||![file getResourceValue:&size forKey:NSURLFileSizeKey error:NULL]||
               !size.unsignedLongLongValue||size.unsignedLongLongValue>4*1024*1024||
               !RKImportHash(file,expected))return NO;
        }
    }
    return YES;
}
// Verify the actual destination directly. Do not compare two NSURL.path
// strings derived from different directory-enumeration APIs.
static NSString *RKExistingUpdateProblem(NSURL *destination,NSDictionary *plan){
    if(!RKImportRealDirectory(destination))return @"Target is not a regular project directory.";
    if(!RKImportJSON(destination,@"recompkit.json")||
       !RKImportHash(RKProjectChild(destination,@"recompkit.json",NO),plan[@"manifest_sha256"]))
        return @"Target manifest SHA-256 differs.";
    for(NSDictionary *entry in plan[@"files"]){
        if(!RKUpdateSourcesMatch(destination,@[entry],YES))
            return [NSString stringWithFormat:@"Target source missing or SHA-256 differs: %@",entry[@"path"]];
    }
    NSString *why=nil;
    if(!RKLoadProjectManifest(destination,&why))return why?:@"Target project inputs are invalid.";
    return nil;
}
static NSString *RKImportExtractedProject(NSURL *root,NSURL *projects,NSURL *inbox,NSString **diagnostic){
    NSURL *project=RKZipProjectRoot(root);
    if(!project)return RKImportError(diagnostic,@"ZIP/folder must contain a single RecompKit project or update root.");
    if(!RKProjectChild(project,@"update-plan.json",NO))return RKImportProjectOrUpdate(projects,project,nil,diagnostic);
    NSDictionary *plan=RKImportJSON(project,@"update-plan.json");
    if(!RKVerifyUpdatePayload(project,plan))return RKImportError(diagnostic,@"Invalid update manifest or source checksums. Download the original update ZIP again.");
    NSString *targetBuild=RKImportJSON(project,@"recompkit.json")[@"build"];
    NSString *targetName=[@"SelfHostProject-Build" stringByAppendingString:targetBuild];
    NSURL *destination=[projects URLByAppendingPathComponent:targetName isDirectory:YES];
    if(!RKImportAbsent(destination)){
        NSString *why=RKExistingUpdateProblem(destination,plan);
        if(why)return RKImportError(diagnostic,[NSString stringWithFormat:@"Existing target not verified: %@ Nothing overwritten.",why]);
        if(diagnostic)*diagnostic=[NSString stringWithFormat:@"Already applied: Build %@ at Projects/%@. Verified manifest, updated sources and project inputs. Nothing copied or built.",targetBuild,targetName];
        return targetName;
    }
    NSMutableArray *bases=[NSMutableArray array],*versions=[NSMutableArray array];
    NSURL *already=nil;
    NSString *alreadyLocation=nil;
    NSUInteger targets=0,conflicts=0;
    NSFileManager *fm=NSFileManager.defaultManager;
    for(NSURL *folder in @[projects,inbox]){
        NSArray *items=[fm contentsOfDirectoryAtURL:folder includingPropertiesForKeys:nil options:0 error:NULL];
        if(!items||items.count>1000)return RKImportError(diagnostic,@"Cannot scan Projects / Imports (permission or folder limit).");
        for(NSURL *item in items){
            @autoreleasepool {
                if(!RKImportRealDirectory(item))continue;
                NSDictionary *mf=RKImportJSON(item,@"recompkit.json");
                NSString *build=mf[@"build"];
                if(!RKSelfHostManifestIdentity(mf))continue;
                if(versions.count<12){
                    NSString *label=[NSString stringWithFormat:@"Build %@ (%@/%@)",build,folder.lastPathComponent,item.lastPathComponent];
                    [versions addObject:label];
                }
                NSURL *manifest=RKProjectChild(item,@"recompkit.json",NO);
                if(RKImportHash(manifest,plan[@"manifest_sha256"])){
                    if(RKUpdateSourcesMatch(item,plan[@"files"],YES)&&RKLoadProjectManifest(item,NULL)){
                        targets++;
                        if(!already){already=item;alreadyLocation=[NSString stringWithFormat:@"%@/%@",folder.lastPathComponent,item.lastPathComponent];}
                    }else conflicts++;
                }else if(RKImportHash(manifest,plan[@"base_manifest_sha256"])){
                    if(RKUpdateSourcesMatch(item,plan[@"files"],NO)&&RKLoadProjectManifest(item,NULL))[bases addObject:item];
                    else conflicts++;
                }
            }
        }
    }
    if(!RKImportAbsent(destination))return RKImportError(diagnostic,@"Target appeared during scan. Retry; nothing overwritten.");
    switch(RKChooseUpdate((unsigned)bases.count,(unsigned)targets,(unsigned)conflicts)){
        case RKUpdateAlready:
            if(diagnostic)*diagnostic=[NSString stringWithFormat:@"Already applied: Build %@ at %@. Verified manifest and updated sources. Nothing copied or built.",targetBuild,alreadyLocation];
            return already.lastPathComponent;
        case RKUpdateApply:
            return RKImportProjectOrUpdate(projects,bases.firstObject,project,diagnostic);
        case RKUpdateAmbiguous:
            return RKImportError(diagnostic,@"Multiple matching base projects. Keep one in Projects or Imports; no source files need replacing.");
        case RKUpdateConflict:
            return RKImportError(diagnostic,@"A matching manifest was found, but required source files or project inputs differ. Nothing changed. Use the intact project.");
        case RKUpdateMissing: {
            NSString *found=versions.count?[versions componentsJoinedByString:@"; "]:@"no self-host projects";
            NSString *required=plan[@"base_build"]?[NSString stringWithFormat:@"Build %@",plan[@"base_build"]]:@"the exact previous build";
            return RKImportError(diagnostic,[NSString stringWithFormat:@"Update to Build %@ needs %@. Found: %@. Copy the intact matching project into this app's Imports folder. Do not edit the manifest.",targetBuild,required,found]);
        }
    }
    return RKImportError(diagnostic,@"No update was applied.");
}
static NSString *RKImportZIPOrFolder(NSURL *source,NSURL *projects,NSURL *inbox,NSString **diagnostic){
    if(!RKImportRealDirectory(projects)||!RKImportRealDirectory(inbox))
        return RKImportError(diagnostic,@"Projects / Imports folder unavailable.");
    if(RKImportRealDirectory(source))return RKImportExtractedProject(source,projects,inbox,diagnostic);
    struct stat st;
    if(!source.isFileURL||lstat(source.fileSystemRepresentation,&st)||!S_ISREG(st.st_mode)||
       st.st_size<=0||st.st_size>16*1024*1024)
        return RKImportError(diagnostic,@"Choose a regular ZIP file up to 16 MiB.");
    NSData *data=[NSData dataWithContentsOfURL:source];
    if(!data||data.length>16*1024*1024)return RKImportError(diagnostic,@"Cannot read ZIP.");
    NSFileManager *fm=NSFileManager.defaultManager;
    NSURL *temp=[fm.temporaryDirectory URLByAppendingPathComponent:
        [@"rk-zip-import-" stringByAppendingString:NSUUID.UUID.UUIDString] isDirectory:YES];
    if(![fm createDirectoryAtURL:temp withIntermediateDirectories:NO attributes:nil error:NULL])
        return RKImportError(diagnostic,@"Cannot create ZIP staging area.");
    @try {
        NSDictionary *state=@{@"root":temp,@"seen":[NSMutableSet set]};
        if(RKZipImport(data.bytes,data.length,RKZipExtractVisitor,(__bridge void *)state))
            return RKImportError(diagnostic,@"Unsupported or invalid ZIP. No project was changed. Use the original update ZIP or Imports folder.");
        return RKImportExtractedProject(temp,projects,inbox,diagnostic);
    } @finally {[fm removeItemAtURL:temp error:NULL];}
}
#endif
