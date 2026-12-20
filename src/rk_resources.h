#ifndef RK_RESOURCES_H
#define RK_RESOURCES_H
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
#define RK_RESOURCE_MAX_FILES 4096
#define RK_RESOURCE_MAX_BYTES (256ull*1024*1024)
typedef struct { char *name; char *path; } rk_resource;
// Expands project-relative files/directories into app-bundle entries (name = project-relative
// path). Rejects symlinks, non-regular files, unsafe/non-ASCII names, reserved top-level names
// (case-insensitive), duplicates and over-limit inputs. Output is sorted by name.
// Returns 0 on success; on failure nothing is allocated.
int rk_resources_collect(const char *root, const char *const *relative, size_t count,
                         const char *const *reserved, size_t reserved_count,
                         rk_resource **out, size_t *out_count, unsigned long long *bytes);
void rk_resources_free(rk_resource *items, size_t count);
#ifdef __cplusplus
}
#endif
#endif
