#ifndef RK_ARCHIVE_H
#define RK_ARCHIVE_H
/* Checks regular (not thin/fat) indexed ar archives of ARM64 iOS Mach-O objects.
 * It does not validate the contents of the symbol index or every relocation. */
int rk_archive_check(const char *path, unsigned *objects);
#endif
