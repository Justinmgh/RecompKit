#import <UIKit/UIKit.h>
#include <dlfcn.h>
#include <cstdint>
#include "vk_probe.hpp"
using Number=uint32_t(*)(void);
static NSString *pathFor(NSString *name){
    return [[NSBundle.mainBundle.privateFrameworksPath stringByAppendingPathComponent:[name stringByAppendingPathExtension:@"framework"]] stringByAppendingPathComponent:name];
}
static NSString *checkWorkspace(void){
    NSString *path=pathFor(@"RKThirtyEngine");
    void *handle=path?dlopen(path.fileSystemRepresentation,RTLD_NOW|RTLD_LOCAL):nullptr;
    if(!handle){const char *why=dlerror();return [NSString stringWithFormat:@"Workspace LOAD FAIL: %s",why?why:"missing path"];}
    auto version=(Number)dlsym(handle,"rk30_version");
    auto result=(Number)dlsym(handle,"rk30_result");
    uint32_t abi=version?version():0,actual=result?result():0;
    BOOL ok=abi==30&&actual==12934;
    return [NSString stringWithFormat:@"Workspace: %@\nABI: %u / 30\nResult: %u / 12934\nStatic -> Base -> Engine -> App",ok?@"PASS":@"FAIL",abi,actual];
}
static NSString *checkVulkan(void){
    NSString *path=pathFor(@"MoltenVK");
    if(!path||![NSFileManager.defaultManager fileExistsAtPath:path])return @"Vulkan: NOT SUPPLIED (optional)";
    void *handle=dlopen(path.fileSystemRepresentation,RTLD_NOW|RTLD_LOCAL);
    if(!handle){const char *why=dlerror();return [NSString stringWithFormat:@"Vulkan LOAD FAIL: %s",why?why:"missing path"];}
    rk30vk::Probe p=rk30vk::run(reinterpret_cast<rk30vk::GetProc>(dlsym(handle,"vkGetInstanceProcAddr")));
    if(p.stage)return [NSString stringWithFormat:@"Vulkan FAIL: stage %d, VkResult %d, devices %u",p.stage,p.result,p.devices];
    return [NSString stringWithFormat:@"Vulkan: INSTANCE + DEVICE ENUMERATION PASS\nPhysical devices: %u",p.devices];
}
@interface RKWorkspaceDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation RKWorkspaceDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    self.window=[[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    UIViewController *vc=[UIViewController new];vc.view.backgroundColor=[UIColor colorWithWhite:0.06 alpha:1];
    UILabel *label=[UILabel new];label.numberOfLines=0;label.textColor=UIColor.whiteColor;label.font=[UIFont monospacedSystemFontOfSize:20 weight:UIFontWeightMedium];
    label.textAlignment=NSTextAlignmentCenter;label.translatesAutoresizingMaskIntoConstraints=NO;
    label.text=[NSString stringWithFormat:@"RecompKit Workspace Lab 30\n\n%@\n\n%@",checkWorkspace(),checkVulkan()];
    [vc.view addSubview:label];[NSLayoutConstraint activateConstraints:@[
        [label.centerYAnchor constraintEqualToAnchor:vc.view.centerYAnchor],
        [label.leadingAnchor constraintEqualToAnchor:vc.view.safeAreaLayoutGuide.leadingAnchor constant:20],
        [label.trailingAnchor constraintEqualToAnchor:vc.view.safeAreaLayoutGuide.trailingAnchor constant:-20]]];
    self.window.rootViewController=vc;[self.window makeKeyAndVisible];return YES;
}
@end
int main(int argc,char **argv){@autoreleasepool{return UIApplicationMain(argc,argv,nil,NSStringFromClass(RKWorkspaceDelegate.class));}}
