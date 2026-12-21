#!/usr/bin/env python3
"""Generate an original Build-11-only device acceptance project."""
import argparse
import json
import pathlib
import sys


def files():
    manifest = {
        "schema": 2, "name": "RKExtended", "bundle_id": "dev.recompkit.extended",
        "version": "1.0", "build": "1",
        "sources": ["app/check.cpp", "app/main.mm"],
        "optimization": "2", "forced_includes": ["config/shared.h"],
        "compiler_options": ["-fwrapv", "-fno-strict-aliasing", "-fno-omit-frame-pointer"],
        "library_targets": [{"name": "Core", "sources": ["core/core.cpp"],
                             "forced_includes": ["config/core.h"], "compiler_options": []}],
        "frameworks": ["UIKit", "Foundation"], "weak_frameworks": ["Metal"],
        "system_libraries": ["z"], "resources": ["Assets"]
    }
    return {
        "recompkit.json": json.dumps(manifest, indent=2) + "\n",
        # No include guards on purpose: an accidental second forced include
        # can fail compilation through redefinition of these structures.
        "config/shared.h": "#define RK_BASE 7\nstruct RKForcedShared { int value; };\n",
        "config/core.h": "#define RK_CORE 2\nstruct RKForcedCore { int value; };\n",
        "core/core.cpp": """int core_result() {
    RKForcedShared shared{RK_BASE};
    RKForcedCore core{RK_CORE};
    return shared.value + core.value;
}
""",
        "app/check.cpp": """#include <climits>
#include <zlib.h>
int core_result();
static bool wraps(int x) { return x + 1 < x; }
int app_result() {
    RKForcedShared shared{RK_BASE};
#ifdef RK_CORE
    #error Core-only header leaked into app
#endif
    volatile int maximum = INT_MAX;
    if (!wraps(maximum)) return -1;
    if (crc32(0, reinterpret_cast<const Bytef *>("123456789"), 9) != 0xcbf43926UL) return -2;
    return core_result() + shared.value + 26;
}
""",
        "app/main.mm": """#import <UIKit/UIKit.h>
#import <Metal/Metal.h>
int app_result();
@interface RKExtendedDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic,strong) UIWindow *window;
@end
@implementation RKExtendedDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application; (void)options;
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    UIViewController *controller = [UIViewController new];
    controller.view.backgroundColor = UIColor.systemBackgroundColor;
    UILabel *label = [UILabel new];
    label.numberOfLines = 0;
    label.textAlignment = NSTextAlignmentCenter;
    label.translatesAutoresizingMaskIntoConstraints = NO;
    NSString *path = [[NSBundle mainBundle] pathForResource:@"message" ofType:@"txt" inDirectory:@"Assets"];
    NSString *contents = path ? [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nullptr] : nil;
    BOOL ok = [contents isEqualToString:@"resource-ok\\n"];
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    label.text = [NSString stringWithFormat:@"Result: %d\\nResources: %@\\nMetal: %@", app_result(), ok ? @"OK" : @"FAILED", device ? @"available" : @"unavailable"];
    [controller.view addSubview:label];
    [NSLayoutConstraint activateConstraints:@[
        [label.centerXAnchor constraintEqualToAnchor:controller.view.centerXAnchor],
        [label.centerYAnchor constraintEqualToAnchor:controller.view.centerYAnchor],
        [label.leadingAnchor constraintGreaterThanOrEqualToAnchor:controller.view.leadingAnchor constant:20]
    ]];
    self.window.rootViewController = controller;
    [self.window makeKeyAndVisible];
    return YES;
}
@end
int main(int argc, char **argv) {
    @autoreleasepool { return UIApplicationMain(argc, argv, nil, NSStringFromClass([RKExtendedDelegate class])); }
}
""",
        "Assets/message.txt": "resource-ok\n",
    }


def prepare(destination):
    destination = pathlib.Path(destination)
    destination.mkdir()  # exclusive; never overwrite existing project.
    for relative, content in files().items():
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content.encode("utf-8"))
    return {"sources": 3, "archives": 1, "expected": 42, "target_header_edit_expected": 43}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=pathlib.Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.destination), indent=2))
    except (OSError, ValueError) as error:
        print(f"Fixture preparation refused: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
