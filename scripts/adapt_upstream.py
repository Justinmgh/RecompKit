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
    # LLVM 22's platform checks key off Darwin (not iOS) for Mach-O linker flags.
    # The explicit iPhoneOS sysroot and arm64-apple-ios target still select iOS.
    # Let try_compile actually link so unavailable libraries are not reported as present.
    text=replace_once(text,'set(CMAKE_SYSTEM_NAME Darwin)','set(CMAKE_SYSTEM_NAME Darwin)\nset(CMAKE_MACOSX_BUNDLE OFF)\nset(CMAKE_OSX_DEPLOYMENT_TARGET 16.0)')
    # Apple's libSystem supplies the POSIX APIs; there is no separate librt on iOS.
    text=replace_once(text,'-DLLVM_HOST_TRIPLE=arm64-apple-ios16.0','-DLLVM_HOST_TRIPLE=arm64-apple-ios16.0 -DHAVE_LIBRT=OFF')
    for kind in ('EXE','SHARED','MODULE'):
        text=replace_once(text,f'set(CMAKE_{kind}_LINKER_FLAGS_INIT "-fuse-ld=lld")\n','')
    # Compiler launcher is allowed to be empty. It is not put into the cache key.
    for build_type in ('Release','MinSizeRel'):
        old=f'-DCMAKE_BUILD_TYPE={build_type} \\'
        new=old+'\n\t\t-DCMAKE_C_COMPILER_LAUNCHER="$RK_CACHE_LAUNCHER" -DCMAKE_CXX_COMPILER_LAUNCHER="$RK_CACHE_LAUNCHER" \\'
        text=replace_once(text,old,new)
    # Build embedded libraries, not standalone iOS Clang executables.
    text=replace_once(text,'-DLLVM_BUILD_TOOLS=OFF','-DLLVM_BUILD_TOOLS=OFF -DCLANG_BUILD_TOOLS=OFF')
    # Fail before the expensive target build if ELF-only linker flags slipped in.
    text=replace_once(text,'$NICE ninja -C "$OUT" -j"$J"',
        '''if grep -Eq '^[[:space:]]*LINK_(FLAGS|LIBRARIES)[[:space:]]*=.*[[:space:]](-Wl,--gc-sections|-Wl,-z,defs|-lrt)([[:space:]]|$)' "$OUT/build.ninja"; then
    echo "Unexpected ELF linker options in iOS build.ninja" >&2
    exit 1
fi
$NICE ninja -C "$OUT" -j"$J"''')
    return text
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--platform',required=True,choices=('macos','linux'))
    p.add_argument('source',type=pathlib.Path);p.add_argument('output',type=pathlib.Path)
    a=p.parse_args()
    a.output.write_text(adapt(a.source.read_text(),a.platform))
