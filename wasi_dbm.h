// Pass a distinct writable bit to SDBM. wasi_sdbm.h restores both bits for open().
#include <sys/types.h>
#include <fcntl.h>
#include "sdbm.h"
static inline DBM *ndbm_open_wasi(char *path, int flags, int mode) {
  if ((flags & O_ACCMODE) == O_RDWR) flags &= ~O_RDONLY;
  return sdbm_open(path, flags, mode);
}
