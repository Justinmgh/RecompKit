#!/usr/bin/env python3
"""Generate a deterministic, original multi-archive RecompKit/CMake fixture."""
import argparse
import json
import pathlib
import sys

COUNT = 32
FACTOR = 7
BIAS = 3
NAME = "RKMultiTarget"
BUNDLE_ID = "dev.recompkit.multitarget"
GROUPS = ("Engine", "Math", "Data")


def expected(factor=FACTOR, bias=BIAS):
    return 3 * COUNT * (COUNT + 1) // 2 + COUNT * (factor + bias)


def sources(group):
    paths = [f"{group.lower()}/unit_{i:02d}.cpp" for i in range(COUNT)]
    if group == "Engine":
        paths.append("engine/total.cpp")
    return paths


def manifest():
    return {
        "schema": 2, "name": NAME, "bundle_id": BUNDLE_ID, "version": "1.0", "build": "1",
        "sources": ["app/check.cpp", "app/main.mm"], "optimization": "1",
        "include_dirs": ["include", "generated"], "defines": {},
        "frameworks": ["UIKit", "Foundation"], "resources": ["Assets"],
        "library_targets": [
            {"name": "Engine", "sources": sources("Engine")},
            {"name": "Math", "sources": sources("Math"), "optimization": "2"},
            {"name": "Data", "sources": sources("Data"), "defines": {"RK_DATA_BIAS": str(BIAS)}},
        ],
    }


def files():
    result = {}
    result["include/units.hpp"] = "#pragma once\n" + "".join(
        f"int {group.lower()}_{i:02d}();\n"
        for group in ("Math", "Data", "Engine") for i in range(COUNT)
    ) + "int engine_total();\n"
    result["include/check.hpp"] = "#pragma once\nint app_result();\n"
    result["config/factor.h.in"] = "#pragma once\n#define RK_FACTOR @RK_FACTOR@\n"
    result["generated/factor.h"] = f"#pragma once\n#define RK_FACTOR {FACTOR}\n"
    result["generated-spec.json"] = json.dumps({
        "schema": 1, "outputs": [{"path": "generated/factor.h", "op": "configure",
                                  "from": "config/factor.h.in", "vars": {"RK_FACTOR": str(FACTOR)}}]
    }, indent=2) + "\n"
    for i in range(COUNT):
        n = f"{i:02d}"
        result[f"math/unit_{n}.cpp"] = (
            '#include "units.hpp"\n#include "factor.h"\n'
            f"int math_{n}() {{ return {i + 1} + RK_FACTOR; }}\n")
        result[f"data/unit_{n}.cpp"] = (
            '#include "units.hpp"\n#ifndef RK_DATA_BIAS\n#error RK_DATA_BIAS missing\n#endif\n'
            f"int data_{n}() {{ return {i + 1} * 2 + RK_DATA_BIAS; }}\n")
        result[f"engine/unit_{n}.cpp"] = (
            '#include "units.hpp"\n'
            f"int engine_{n}() {{ return math_{n}() + data_{n}(); }}\n")
    result["engine/total.cpp"] = '#include "units.hpp"\nint engine_total() {\n    return ' + (
        " +\n           ".join(f"engine_{i:02d}()" for i in range(COUNT))) + ";\n}\n"
    result["app/check.cpp"] = '#include "units.hpp"\n#include "check.hpp"\nint app_result() { return engine_total(); }\n'
    result["host/main.cpp"] = '#include <iostream>\n#include "check.hpp"\nint main() { std::cout << app_result() << "\\n"; }\n'
    result["app/main.mm"] = """#import <UIKit/UIKit.h>
#include "check.hpp"

@interface RKFixtureDelegate : UIResponder <UIApplicationDelegate>
@property(nonatomic, strong) UIWindow *window;
@end
@implementation RKFixtureDelegate
- (BOOL)application:(UIApplication *)application didFinishLaunchingWithOptions:(NSDictionary *)options {
    (void)application; (void)options;
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    UIViewController *controller = [UIViewController new];
    controller.view.backgroundColor = UIColor.systemBackgroundColor;
    UILabel *label = [UILabel new];
    label.translatesAutoresizingMaskIntoConstraints = NO;
    label.numberOfLines = 0;
    label.textAlignment = NSTextAlignmentCenter;
    NSString *path = [[NSBundle mainBundle] pathForResource:@"message" ofType:@"txt" inDirectory:@"Assets"];
    NSString *contents = path ? [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nullptr] : nil;
    BOOL ok = [contents isEqualToString:@"resource-ok\\n"];
    label.text = [NSString stringWithFormat:@"Result: %d\\nResources: %@", app_result(), ok ? @"OK" : @"FAILED"];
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
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass([RKFixtureDelegate class]));
    }
}
"""
    result["Assets/message.txt"] = "resource-ok\n"
    cmake = """cmake_minimum_required(VERSION 3.20)
project(RKMultiTarget LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(RK_FACTOR 7 CACHE STRING "Fixture arithmetic factor")
set(GENERATED_DIR "${CMAKE_CURRENT_BINARY_DIR}/generated")
file(MAKE_DIRECTORY "${GENERATED_DIR}")
configure_file(config/factor.h.in "${GENERATED_DIR}/factor.h" @ONLY)
set_source_files_properties("${GENERATED_DIR}/factor.h" PROPERTIES GENERATED TRUE)
"""
    for group in GROUPS:
        cmake += f"add_library({group} STATIC\n    " + "\n    ".join(sources(group))
        if group == "Math":
            cmake += '\n    "${GENERATED_DIR}/factor.h"'
        cmake += ")\n"
    cmake += """target_link_libraries(Engine PRIVATE Math Data)
target_compile_definitions(Data PRIVATE RK_DATA_BIAS=3)
if(CMAKE_SYSTEM_NAME STREQUAL "iOS")
    enable_language(OBJCXX)
    add_executable(RKMultiTarget MACOSX_BUNDLE app/check.cpp app/main.mm Assets/message.txt)
    set_target_properties(RKMultiTarget PROPERTIES OBJCXX_STANDARD 20 OBJCXX_STANDARD_REQUIRED YES
        OBJCXX_EXTENSIONS OFF MACOSX_BUNDLE_GUI_IDENTIFIER dev.recompkit.multitarget)
    target_compile_options(RKMultiTarget PRIVATE "$<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>")
    target_link_libraries(RKMultiTarget PRIVATE "-framework UIKit" "-framework Foundation")
    set_source_files_properties(Assets/message.txt PROPERTIES MACOSX_PACKAGE_LOCATION Assets)
else()
    add_executable(RKMultiTarget app/check.cpp host/main.cpp)
endif()
target_link_libraries(RKMultiTarget PRIVATE Engine)
foreach(target IN ITEMS Engine Math Data RKMultiTarget)
    target_include_directories(${target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/include" "${GENERATED_DIR}")
    if(target STREQUAL "Math")
        target_compile_options(${target} PRIVATE -O2)
    else()
        target_compile_options(${target} PRIVATE -O1)
    endif()
endforeach()
"""
    result["CMakeLists.txt"] = cmake
    result["recompkit.json"] = json.dumps(manifest(), indent=2) + "\n"
    return result


def prepare(destination):
    destination = pathlib.Path(destination)
    if destination.exists() or destination.is_symlink():
        raise ValueError(f"refusing existing output: {destination}")
    if not destination.parent.is_dir():
        raise ValueError("output parent must exist")
    # Exclusive directory creation cannot replace an existing project.
    # An I/O error leaves the incomplete directory for inspection; never
    # delete or overwrite a pre-existing path to recover.
    destination.mkdir()
    for relative, content in files().items():
        path = destination / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content.encode("utf-8"))
    return {"sources": 3 * COUNT + 3, "archives": 3, "expected": expected(),
            "header_edit_expected": expected(FACTOR + 1)}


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
