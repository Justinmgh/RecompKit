#ifndef RK_ZIP_H
#define RK_ZIP_H
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct { const char *name; const char *path; } rk_zip_entry;
int rk_zip_store(const char *output, const rk_zip_entry *entries, size_t count);
#ifdef __cplusplus
}
#endif
#endif
