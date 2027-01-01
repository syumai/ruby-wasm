// Use 64-bit exponent arithmetic inside BigDecimal only. Include the ABI
// headers first so VALUE, pointers and allocation sizes remain wasm32.
#define RUBY_NO_OLD_COMPATIBILITY
#include "ruby/ruby.h"
#include "ruby/util.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <ctype.h>
#include <errno.h>
#undef SIGNED_VALUE
#define SIGNED_VALUE int64_t
#define ssize_t int64_t
#undef INTPTR_MIN
#undef INTPTR_MAX
#define INTPTR_MIN INT64_MIN
#define INTPTR_MAX INT64_MAX
#undef SSIZET2NUM
#undef NUM2SSIZET
#define SSIZET2NUM LL2NUM
#define NUM2SSIZET NUM2LL
#undef PRIdSIZE
#undef PRIdVALUE
#define PRIdSIZE PRId64
#define PRIdVALUE PRId64
#define size_t uint64_t
#undef PRIuSIZE
#define PRIuSIZE PRIu64

// Preserve wasm32 ABI boundaries for allocation, string lengths and dsize.
static inline uint32_t decimal_length(uint64_t n) {
    if (n > INT32_MAX) rb_raise(rb_eRangeError, "BigDecimal result too large for wasm32");
    return (uint32_t)n;
}
#define rb_data_typed_object_zalloc(k,n,t) rb_data_typed_object_zalloc(k,decimal_length(n),t)
#undef rb_usascii_str_new
#define rb_usascii_str_new(p,n) rb_usascii_str_new(p,decimal_length(n))
static uint64_t decimal_memsize64(const void *);
static __SIZE_TYPE__ BigDecimal_memsize(const void *p) {
    return (uint32_t)decimal_memsize64(p);
}
#define BigDecimal_memsize(p) decimal_memsize64(p)
