#pragma once
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Deterministic, indexed Darwin archive; output must not already exist. */
int rk_archive_write(const char *output,const char *const *paths,size_t count);
#ifdef __cplusplus
}
#endif
