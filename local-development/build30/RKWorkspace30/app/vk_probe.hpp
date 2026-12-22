#ifndef RK30_VK_PROBE_HPP
#define RK30_VK_PROBE_HPP
#include <cstdint>
#include <cstring>
#include <vector>
// Minimal Vulkan 1.0 ARM64 ABI for this isolated probe; no Vulkan SDK required.
// Only calls instance creation and physical-device enumeration; no queues or rendering.
namespace rk30vk {
struct Instance_T;struct Physical_T;
using Instance=Instance_T*;using Physical=Physical_T*;
using Result=int32_t;
using Generic=void(*)(void);
using GetProc=Generic(*)(Instance,const char*);
struct Application { int32_t type; const void *next; const char *app; uint32_t version; const char *engine; uint32_t engineVersion; uint32_t api; };
struct CreateInfo { int32_t type; const void *next; uint32_t flags; const Application *app; uint32_t layerCount; const char *const *layers; uint32_t extCount; const char *const *extensions; };
struct Extension { char name[256]; uint32_t version; };
static_assert(sizeof(Application)==48 && sizeof(CreateInfo)==64 && sizeof(Extension)==260);
using EnumerateExtensions=Result(*)(const char*,uint32_t*,Extension*);
using Create=Result(*)(const CreateInfo*,const void*,Instance*);
using Destroy=void(*)(Instance,const void*);
using EnumerateDevices=Result(*)(Instance,uint32_t*,Physical*);
struct Probe { int stage; int32_t result; uint32_t devices; };
inline Probe run(GetProc get){
    if(!get)return {1,0,0};
    auto extensions=reinterpret_cast<EnumerateExtensions>(get(nullptr,"vkEnumerateInstanceExtensionProperties"));
    auto create=reinterpret_cast<Create>(get(nullptr,"vkCreateInstance"));
    if(!extensions||!create)return {2,0,0};
    uint32_t count=0;Result rc=extensions(nullptr,&count,nullptr);
    if(rc!=0||count>4096)return {3,rc,0};
    std::vector<Extension> list(count);
    if(count){rc=extensions(nullptr,&count,list.data());if(rc!=0||count>list.size())return {3,rc,0};}
    const char *portability="VK_KHR_portability_enumeration";bool supported=false;
    for(uint32_t i=0;i<count;i++)if(std::strncmp(list[i].name,portability,sizeof(list[i].name))==0)supported=true;
    Application app{0,nullptr,"RKWorkspace30",1,"RecompKit",1,1u<<22};
    CreateInfo info{1,nullptr,supported?1u:0u,&app,0,nullptr,supported?1u:0u,supported?&portability:nullptr};
    Instance instance=nullptr;rc=create(&info,nullptr,&instance);
    if(rc!=0||!instance)return {4,rc,0};
    auto destroy=reinterpret_cast<Destroy>(get(instance,"vkDestroyInstance"));
    auto devices=reinterpret_cast<EnumerateDevices>(get(instance,"vkEnumeratePhysicalDevices"));
    if(!destroy)return {5,0,0};
    if(!devices){destroy(instance,nullptr);return {5,0,0};}
    uint32_t total=0;rc=devices(instance,&total,nullptr);
    if(rc!=0||!total||total>64){destroy(instance,nullptr);return {6,rc,total};}
    std::vector<Physical> handles(total);uint32_t actual=total;
    rc=devices(instance,&actual,handles.data());
    bool valid=rc==0&&actual>0&&actual<=total;
    if(valid)for(uint32_t i=0;i<actual;i++)if(!handles[i])valid=false;
    destroy(instance,nullptr);
    return {valid?0:6,rc,actual};
}
}
#endif
