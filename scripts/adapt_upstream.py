"""Produce a local macOS adaptation of the pinned upstream shell recipe."""
import argparse,pathlib
def replace_once(text,old,new):
    if text.count(old)!=1:
        raise ValueError(f"Upstream layout changed: {old}")
    return text.replace(old,new,1)
def adapt(text, platform):
    text=replace_once(text,'SDK=$IPAB_HOME/sdks/iPhoneOS26.5.sdk','SDK=${RK_SDK:?Set RK_SDK}')
    if platform=='linux':
        return text
    if platform!='macos':
        raise ValueError('unsupported host')
    text=replace_once(text,' -DLLVM_USE_LINKER=lld','')
    text=replace_once(text,'set(CMAKE_SYSTEM_NAME Darwin)','set(CMAKE_SYSTEM_NAME iOS)\nset(CMAKE_MACOSX_BUNDLE OFF)\nset(CMAKE_OSX_DEPLOYMENT_TARGET 16.0)\nset(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)')
    for kind in ('EXE','SHARED','MODULE'):
        text=replace_once(text,f'set(CMAKE_{kind}_LINKER_FLAGS_INIT "-fuse-ld=lld")\n','')
    # Compiler launcher is allowed to be empty. It is not put into the cache key.
    for build_type in ('Release','MinSizeRel'):
        old=f'-DCMAKE_BUILD_TYPE={build_type} \\'
        new=old+'\n\t\t-DCMAKE_C_COMPILER_LAUNCHER="$RK_CACHE_LAUNCHER" -DCMAKE_CXX_COMPILER_LAUNCHER="$RK_CACHE_LAUNCHER" \\'
        text=replace_once(text,old,new)
    # Build embedded libraries, not standalone iOS Clang executables.
    text=replace_once(text,'-DLLVM_BUILD_TOOLS=OFF','-DLLVM_BUILD_TOOLS=OFF -DCLANG_BUILD_TOOLS=OFF')
    return text
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--platform',required=True,choices=('macos','linux'))
    p.add_argument('source',type=pathlib.Path);p.add_argument('output',type=pathlib.Path)
    a=p.parse_args()
    a.output.write_text(adapt(a.source.read_text(),a.platform))
