#!/usr/bin/env python3
"""Generate a bigger original C++20 device fixture; no toolchain bundled."""
import argparse
import importlib.util
import pathlib
import json

def prepare(destination, count=128):
    if count not in (128,256):raise ValueError("supported fixture sizes: 128 or 256 per target")
    spec=importlib.util.spec_from_file_location("fixture",pathlib.Path(__file__).with_name("prepare-cmake-fixture.py"))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    fixture.COUNT=count
    fixture.NAME="RKScaleLarge" if count==128 else "RKScaleXL"
    fixture.BUNDLE_ID="dev.recompkit.scalelarge" if count==128 else "dev.recompkit.scalexl"
    output=pathlib.Path(destination)
    output.mkdir()
    content=fixture.files()
    content["CMakeLists.txt"]=content["CMakeLists.txt"].replace("RKMultiTarget",fixture.NAME).replace("dev.recompkit.multitarget",fixture.BUNDLE_ID)
    # A subset actually instantiates STL/C++20 templates; preserve exact result.
    for i in range(0,count,16):
        path=f"math/unit_{i:02d}.cpp"
        content[path]=content[path].replace('#include "factor.h"','#include "factor.h"\n#include <array>\n#include <numeric>\n#include <type_traits>\ntemplate<int N> constexpr int sum() { std::array<int,2> a{N,RK_FACTOR}; return std::accumulate(a.begin(),a.end(),0); }\nstatic_assert(sum<1>()==1+RK_FACTOR);').replace(f"return {i+1} + RK_FACTOR;",f"return sum<{i+1}>();")
    for path,text in sorted(content.items()):
        p=output/path;p.parent.mkdir(parents=True,exist_ok=True)
        with p.open("x",encoding="utf-8") as f:f.write(text)
    return {"translation_units":3*count+3,"archives":3,"result":fixture.expected(),"header_edit_result":fixture.expected(8)}

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("destination",type=pathlib.Path);parser.add_argument("--count",type=int,choices=(128,256),default=128)
    args=parser.parse_args();print(json.dumps(prepare(args.destination,args.count),indent=2))
