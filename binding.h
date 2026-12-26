#pragma once
#include <cstdint>
#include <string>

uint64_t ruby_new();
std::string ruby_eval(uint64_t h, const char *source, const char *filename, uint64_t mode);
std::string ruby_close(uint64_t h);
