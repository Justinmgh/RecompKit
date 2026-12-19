#ifndef RK_MACHO_H
#define RK_MACHO_H
typedef struct { unsigned platform, minos, sdk, has_signature; } rk_macho_info;
/* Validates thin arm64 MH_EXECUTE and bounded LC_BUILD_VERSION for iOS device. */
int rk_macho_check(const char *path, rk_macho_info *info);
#endif
