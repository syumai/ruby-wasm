#include <wasi/api.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
// wasi-libc omits mkstemp. Bootsnap supplies a six-X template.
static int gruby_mkstemp(char *name) {
    size_t n = strlen(name);
    if (n < 6 || strcmp(name + n - 6, "XXXXXX")) { errno = EINVAL; return -1; }
    for (int tries = 0; tries < 128; ++tries) {
        unsigned char bytes[6];
        if (__wasi_random_get(bytes, sizeof(bytes))) { errno = EIO; return -1; }
        for (int i = 0; i < 6; ++i)
            name[n - 6 + i] = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-"[bytes[i] & 63];
        int fd = open(name, O_RDWR | O_CREAT | O_EXCL, 0600);
        if (fd >= 0 || errno != EEXIST) return fd;
    }
    return -1;
}
#define mkstemp gruby_mkstemp
