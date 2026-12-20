#define _POSIX_C_SOURCE 200809L
#include "rk_framework.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

static uint32_t le(const unsigned char *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }

static int copy_name(const unsigned char *cmd, uint32_t size, char *out) {
    if (size < 24) return 1;
    uint32_t off = le(cmd + 8);
    if (off < 24 || off >= size) return 1;
    size_t room = size - off, n = strnlen((const char *)cmd + off, room);
    if (n == room || n == 0 || n >= RK_DYLIB_PATH_MAX) return 1;
    for (size_t i = 0; i < n; i++) if (cmd[off+i] < 32 || cmd[off+i] >= 127) return 1;
    memcpy(out, cmd + off, n + 1);
    return 0;
}

int rk_dylib_check(const char *path, rk_dylib_info *info) {
    if (!path || !info) return 1;
    memset(info, 0, sizeof *info);
    FILE *f = fopen(path, "rb");
    if (!f) return 1;
    int rc = 5;
    unsigned char h[32], *cmds = NULL;
    unsigned ids = 0, builds = 0;
    if (fseek(f, 0, SEEK_END)) { rc = 1; goto done; }
    long len = ftell(f);
    if (len < 32 || fseek(f, 0, SEEK_SET) || fread(h, 1, 32, f) != 32) goto done;
    if (le(h) != 0xfeedfacf) { rc = 2; goto done; }
    if (le(h + 4) != 0x0100000c || le(h + 12) != 6) { rc = 2; goto done; }
    uint32_t n = le(h + 16), sz = le(h + 20);
    if (sz > 1024 * 1024 || (uint64_t)sz > (uint64_t)len - 32 || n > sz / 8 || n > 4096) goto done;
    cmds = malloc(sz ? sz : 1);
    if (!cmds || fread(cmds, 1, sz, f) != sz) goto done;
    uint32_t pos = 0;
    for (uint32_t i = 0; i < n; i++) {
        if (sz - pos < 8) goto done;
        uint32_t type = le(cmds + pos), size = le(cmds + pos + 4);
        if (size < 8 || size > sz - pos || (size & 7)) goto done;
        const unsigned char *cmd = cmds + pos;
        if (type == 0x32) {
            if (builds++ || size < 24 || le(cmd + 20) > (size - 24) / 8) goto done;
            info->platform = le(cmd + 8); info->minos = le(cmd + 12); info->sdk = le(cmd + 16);
        } else if (type == 0xd) {
            if (ids++ || copy_name(cmd, size, info->install_name)) { rc = 6; goto done; }
        } else if (type == 0xc || type == 0x80000018u || type == 0x8000001fu || type == 0x20 || type == 0x23) {
            if (info->dep_count >= RK_DYLIB_DEPS_MAX) { rc = 7; goto done; }
            if (copy_name(cmd, size, info->deps[info->dep_count++])) goto done;
        } else if (type == 0x1d) {
            info->has_signature = 1;
        }
        pos += size;
    }
    if (pos != sz || builds != 1) goto done;
    if (ids != 1) { rc = 6; goto done; }
    if (info->platform != 2) { rc = 3; goto done; }
    if (!info->minos || info->minos > 0x100000) { rc = 4; goto done; }
    rc = 0;
done:
    free(cmds);
    fclose(f);
    if (rc) memset(info, 0, sizeof *info);
    return rc;
}

static int regular(const char *path, off_t min, off_t max) {
    struct stat st;
    return !lstat(path, &st) && S_ISREG(st.st_mode) && st.st_size >= min && st.st_size <= max;
}

int rk_framework_check(const char *dir, rk_dylib_info *info) {
    if (!dir || !info) return 1;
    size_t len = strlen(dir);
    while (len > 1 && dir[len - 1] == '/') len--;
    const char *base = dir;
    for (size_t i = 0; i < len; i++) if (dir[i] == '/') base = dir + i + 1;
    size_t blen = (size_t)(dir + len - base);
    static const char suffix[] = ".framework";
    if (blen <= sizeof suffix - 1 || memcmp(base + blen - (sizeof suffix - 1), suffix, sizeof suffix - 1)) return 1;
    size_t stem = blen - (sizeof suffix - 1);
    if (stem > RK_FRAMEWORK_NAME_MAX || !((base[0] >= 'A' && base[0] <= 'Z') || (base[0] >= 'a' && base[0] <= 'z'))) return 1;
    for (size_t i = 0; i < stem; i++) {
        char c = base[i];
        if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-')) return 1;
    }
    struct stat st;
    if (lstat(dir, &st) || !S_ISDIR(st.st_mode)) return 1;
    char *plist = malloc(len + 16), *binary = malloc(len + stem + 2);
    if (!plist || !binary) { free(plist); free(binary); return 1; }
    snprintf(plist, len + 16, "%.*s/Info.plist", (int)len, dir);
    snprintf(binary, len + stem + 2, "%.*s/%.*s", (int)len, dir, (int)stem, base);
    int rc = 1;
    if (regular(plist, 1, 1024 * 1024) && regular(binary, 32, (off_t)1 << 31)) {
        rc = rk_dylib_check(binary, info);
        char expect[RK_DYLIB_PATH_MAX * 2];
        snprintf(expect, sizeof expect, "@rpath/%.*s.framework/%.*s", (int)stem, base, (int)stem, base);
        if (!rc && strcmp(info->install_name, expect)) { rc = 6; memset(info, 0, sizeof *info); }
    }
    free(plist); free(binary);
    return rc;
}

int rk_framework_dep_ok(const char *dep, const char *const *stems, size_t count) {
    if (!dep) return 0;
    if (!strncmp(dep, "/usr/lib/", 9) || !strncmp(dep, "/System/Library/", 16)) return !strstr(dep, "..");
    if (strncmp(dep, "@rpath/", 7)) return 0;
    for (size_t i = 0; i < count; i++) {
        char expect[RK_DYLIB_PATH_MAX * 2];
        snprintf(expect, sizeof expect, "@rpath/%s.framework/%s", stems[i], stems[i]);
        if (!strcmp(dep, expect)) return 1;
    }
    return 0;
}
