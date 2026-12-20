#define _POSIX_C_SOURCE 200809L
#include "rk_resources.h"
#include <dirent.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

typedef struct { rk_resource *items; size_t count, cap, visited; unsigned long long bytes; } list;

static int safe_component(const char *s, size_t n) {
    if (!n || n > 255 || (n == 1 && s[0] == '.') || (n == 2 && s[0] == '.' && s[1] == '.')) return 0;
    for (size_t i = 0; i < n; i++) if ((unsigned char)s[i] < 32 || (unsigned char)s[i] >= 127 || s[i] == ':' || s[i] == '\\' || s[i] == '/') return 0;
    return 1;
}
static int safe_relative(const char *rel) {
    size_t len = strlen(rel);
    if (!len || len > 1024) return 0;
    const char *p = rel;
    while (1) {
        const char *q = strchr(p, '/');
        size_t n = q ? (size_t)(q - p) : strlen(p);
        if (!safe_component(p, n)) return 0;
        if (!q) return 1;
        p = q + 1;
    }
}
static char *join(const char *a, const char *b) {
    size_t x = strlen(a), y = strlen(b);
    char *r = malloc(x + y + 2);
    if (!r) return NULL;
    memcpy(r, a, x); r[x] = '/'; memcpy(r + x + 1, b, y + 1);
    return r;
}
static int add(list *l, const char *name, const char *path, off_t size) {
    if (l->count >= RK_RESOURCE_MAX_FILES || size < 0 || (unsigned long long)size > RK_RESOURCE_MAX_BYTES ||
        l->bytes + (unsigned long long)size > RK_RESOURCE_MAX_BYTES) return 1;
    if (l->count == l->cap) {
        size_t cap = l->cap ? l->cap * 2 : 64;
        rk_resource *grown = realloc(l->items, cap * sizeof *grown);
        if (!grown) return 1;
        l->items = grown; l->cap = cap;
    }
    char *n = strdup(name), *p = strdup(path);
    if (!n || !p) { free(n); free(p); return 1; }
    l->items[l->count++] = (rk_resource){n, p};
    l->bytes += (unsigned long long)size;
    return 0;
}
static int walk(list *l, const char *name, const char *path, int depth) {
    struct stat st;
    if (depth > 16 || ++l->visited > 8192 || !safe_relative(name) || lstat(path, &st)) return 1;
    if (S_ISREG(st.st_mode)) {
        const char *base = strrchr(name, '/');
        base = base ? base + 1 : name;
        return strcmp(base, ".DS_Store") ? add(l, name, path, st.st_size) : 0;
    }
    if (!S_ISDIR(st.st_mode)) return 1;
    DIR *d = opendir(path);
    if (!d) return 1;
    int rc = 0;
    struct dirent *e;
    while (!rc) {
        errno = 0; e = readdir(d);
        if (!e) { if (errno) rc = 1; break; }
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        if (!safe_component(e->d_name, strlen(e->d_name))) { rc = 1; break; }
        char *cn = join(name, e->d_name), *cp = join(path, e->d_name);
        rc = (!cn || !cp) ? 1 : walk(l, cn, cp, depth + 1);
        free(cn); free(cp);
    }
    closedir(d);
    return rc;
}
// Compare both leaf files and directory components; a file cannot also be a directory.
static int names_collide(const char *a, const char *b) {
    while (1) {
        size_t na = strcspn(a, "/"), nb = strcspn(b, "/");
        if (na != nb || strncasecmp(a, b, na)) return 0;
        if (memcmp(a, b, na) || !a[na] || !b[nb]) return 1;
        a += na + 1; b += nb + 1;
    }
}
static int by_name(const void *a, const void *b) { return strcmp(((const rk_resource *)a)->name, ((const rk_resource *)b)->name); }

void rk_resources_free(rk_resource *items, size_t count) {
    for (size_t i = 0; items && i < count; i++) { free(items[i].name); free(items[i].path); }
    free(items);
}

int rk_resources_collect(const char *root, const char *const *relative, size_t count,
                         const char *const *reserved, size_t reserved_count,
                         rk_resource **out, size_t *out_count, unsigned long long *bytes) {
    if (!out || !out_count) return 1;
    *out = NULL; *out_count = 0; if (bytes) *bytes = 0;
    struct stat root_stat;
    if (!root || (count && !relative) || count > 64 || (reserved_count && !reserved) ||
        lstat(root, &root_stat) || !S_ISDIR(root_stat.st_mode)) return 1;
    list l = {0};
    int rc = 0;
    for (size_t i = 0; i < count && !rc; i++) {
        if (!relative[i] || !safe_relative(relative[i])) { rc = 1; break; }
        // Every component below the project root must be a real directory, not a link.
        char *prefix = strdup(root);
        char *copy = strdup(relative[i]);
        if (!prefix || !copy) { free(prefix); free(copy); rc = 1; break; }
        char *cursor = copy; int depth = -1;
        while (cursor && !rc) {
            char *part = cursor;
            cursor = strchr(part, '/');
            if (cursor) *cursor++ = '\0';
            if (++depth > 16) { rc = 1; break; }
            char *next = join(prefix, part);
            struct stat st;
            if (!next || lstat(next, &st) || S_ISLNK(st.st_mode) || (cursor && !S_ISDIR(st.st_mode))) rc = 1;
            free(prefix); prefix = next;
        }
        free(copy);
        if (!rc) rc = walk(&l, relative[i], prefix, depth);
        free(prefix);
    }
    for (size_t i = 0; !rc && i < l.count; i++) {
        size_t n = strcspn(l.items[i].name, "/");
        for (size_t r = 0; r < reserved_count; r++)
            if (strlen(reserved[r]) == n && !strncasecmp(l.items[i].name, reserved[r], n)) rc = 1;
    }
    if (!rc) {
        // Compare file and directory components case-insensitively. A case-sensitive
        // sort alone misses collisions separated by other filenames.
        for (size_t i = 0; i < l.count && !rc; i++)
            for (size_t j = 0; j < i && !rc; j++) {
                if (names_collide(l.items[i].name, l.items[j].name)) rc = 1;
            }
        if (!rc && l.count > 1) qsort(l.items, l.count, sizeof *l.items, by_name);
    }
    if (rc) { rk_resources_free(l.items, l.count); return rc; }
    *out = l.items; *out_count = l.count; if (bytes) *bytes = l.bytes;
    return 0;
}
