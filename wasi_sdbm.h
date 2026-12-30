#include <fcntl.h>
// SDBM tests the access bits independently. WASI has O_RDWR = O_RDONLY | O_WRONLY.
static inline int sdbm_open_wasi(const char *path, int flags, int mode) {
  if ((flags & O_ACCMODE) == O_WRONLY) flags |= O_RDONLY;
  return open(path, flags, mode);
}
#undef O_RDWR
#define O_RDWR O_WRONLY
#define open sdbm_open_wasi
