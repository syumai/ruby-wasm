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

// Preview1 does not carry ownership. The Go reactor allocates inodes in
// order on its private MemFS (device 1). Preserve root ownership of the
// image and report the configured guest identity on newly created inodes.
// This metadata is independent of host credentials and is not an ACL.
#include <sys/stat.h>
static uid_t guest_id;
static uint64_t image_end;

void gruby_set_identity(uid_t id, uint64_t end) {
    guest_id = id;
    image_end = end;
}

uid_t getuid(void) { return guest_id; }
uid_t geteuid(void) { return guest_id; }
gid_t getgid(void) { return guest_id; }
gid_t getegid(void) { return guest_id; }

static int guest_ownership(int result, struct stat *st) {
    if (result == 0 && guest_id && st->st_dev == 1 && st->st_ino > image_end) {
        st->st_uid = guest_id;
        st->st_gid = guest_id;
    }
    return result;
}

int __real_stat(const char *, struct stat *);
int __real_lstat(const char *, struct stat *);
int __real_fstat(int, struct stat *);
int __real_fstatat(int, const char *, struct stat *, int);

int __wrap_stat(const char *path, struct stat *st) {
    return guest_ownership(__real_stat(path, st), st);
}
int __wrap_lstat(const char *path, struct stat *st) {
    return guest_ownership(__real_lstat(path, st), st);
}
int __wrap_fstat(int fd, struct stat *st) {
    return guest_ownership(__real_fstat(fd, st), st);
}
int __wrap_fstatat(int fd, const char *path, struct stat *st, int flags) {
    return guest_ownership(__real_fstatat(fd, path, st, flags), st);
}
