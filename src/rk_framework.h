#ifndef RK_FRAMEWORK_H
#define RK_FRAMEWORK_H
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
#define RK_FRAMEWORK_NAME_MAX 64
#define RK_DYLIB_PATH_MAX 256
#define RK_DYLIB_DEPS_MAX 64
typedef struct {
    unsigned platform, minos, sdk, has_signature;
    char install_name[RK_DYLIB_PATH_MAX];
    unsigned dep_count;
    char deps[RK_DYLIB_DEPS_MAX][RK_DYLIB_PATH_MAX];
} rk_dylib_info;
// Thin arm64 MH_DYLIB for iOS device with minos <= 16.0. Collects the install name and
// dependent dylibs. Returns 0 or a nonzero reason (1 I/O, 2 not thin arm64 dylib,
// 3 platform, 4 minimum OS too new, 5 malformed, 6 missing/duplicate install name, 7 too many deps).
int rk_dylib_check(const char *path, rk_dylib_info *info);
// dir must be <Stem>.framework (flat iOS layout): regular Info.plist and regular binary <Stem>
// whose install name is @rpath/<Stem>.framework/<Stem>. Symlinks are rejected.
int rk_framework_check(const char *dir, rk_dylib_info *info);
// A dependency is acceptable if it is a system path or @rpath to a framework in stems.
int rk_framework_dep_ok(const char *dep, const char *const *stems, size_t count);
#ifdef __cplusplus
}
#endif
#endif
