#include "binding.h"
#include <cstdlib>
extern "C" {
uint64_t session_new();
char *session_eval(uint64_t, const char *, const char *, uint64_t, size_t *);
int session_close(uint64_t);
}

uint64_t ruby_new() { return session_new(); }
std::string ruby_eval(uint64_t h, const char *source, const char *filename, uint64_t mode) {
    size_t size = 0;
    char *data = session_eval(h, source, filename, mode, &size);
    if (!data) return "eInvalid or closed Ruby session";
    std::string result(data, size);
    free(data);
    return result;
}
std::string ruby_close(uint64_t h) { return std::to_string(session_close(h)); }
