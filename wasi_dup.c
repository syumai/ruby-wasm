// CRuby's wasm/missing.c supplies weak ENOTSUP stubs. On WASI hosts with
// a virtual /dev/fd, opening a descriptor there shares the open file and
// its position. No nonstandard imports are needed by sandbox workers.
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <unistd.h>
#include <wasi/api.h>
#include <wasi/libc.h>

static int descriptor_mode(int fd) {
    __wasi_fdstat_t st;
    __wasi_errno_t error = __wasi_fd_fdstat_get(fd, &st);
    if (error) {
        errno = error;
        return -1;
    }
    int mode = 0;
    if (st.fs_rights_base & __WASI_RIGHTS_FD_READ) mode |= O_RDONLY;
    if (st.fs_rights_base & __WASI_RIGHTS_FD_WRITE) mode |= O_WRONLY;
    if (!mode) {
        errno = ENOTSUP;
        return -1;
    }
    return mode;
}

int dup(int fd) {
    int mode = descriptor_mode(fd);
    if (mode < 0) return -1;
    char path[32];
    snprintf(path, sizeof(path), "/dev/fd/%d", fd);
    int copy = open(path, mode);
    if (copy < 0 && errno == ENOENT) errno = ENOTSUP;
    return copy;
}

int dup2(int fd, int target) {
    if (target < 0) {
        errno = EBADF;
        return -1;
    }
    if (fd == target) return descriptor_mode(fd) < 0 ? -1 : fd;
    int copy = dup(fd);
    if (copy < 0 || copy == target) return copy;
    if (__wasilibc_fd_renumber(copy, target) < 0) {
        int error = errno;
        close(copy);
        errno = error;
        return -1;
    }
    return target;
}
