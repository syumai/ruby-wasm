#include <ruby.h>
#include <ruby/encoding.h>
#include <stdint.h>

#include <wasi/api.h>

// The Go reactor intercepts this reserved descriptor before normal WASI I/O.
// Only CRuby computes buffer addresses. No address is accepted from Ruby code.
#define GRUBY_NATIVE_FD 0x47525542
#define GRUBY_LIMIT 65536
typedef struct {
    uint32_t offset, length, frozen;
} native_string;
typedef struct {
    uint32_t name, name_len, index, input, input_len, output, capacity, count;
    native_string strings[];
} native_frame;

static VALUE native_call(VALUE self, VALUE name, VALUE method, VALUE input, VALUE strings) {
    unsigned index = NUM2UINT(method);
    Check_Type(name, T_STRING);
    Check_Type(input, T_STRING);
    Check_Type(strings, T_ARRAY);
    long count = RARRAY_LEN(strings);
    if (count > 4096 || RSTRING_LEN(input) > GRUBY_LIMIT)
        rb_raise(rb_eArgError, "native call too large");

    // Keep the references stable through allocations and any guest GC.
    VALUE roots = rb_ary_dup(strings);
    size_t size = sizeof(native_frame) + count * sizeof(native_string);
    VALUE storage = rb_str_new(NULL, size);
    VALUE result = rb_str_new(NULL, GRUBY_LIMIT);
    for (long i = 0; i < count; i++) {
        VALUE str = RARRAY_AREF(roots, i);
        Check_Type(str, T_STRING);
        if (!OBJ_FROZEN(str)) rb_str_modify(str);
    }

    // No Ruby allocations, callbacks or memory growth while pointers are live.
    native_frame *frame = (native_frame *)RSTRING_PTR(storage);
    *frame = (native_frame){(uintptr_t)RSTRING_PTR(name), RSTRING_LEN(name), index,
                            (uintptr_t)RSTRING_PTR(input), RSTRING_LEN(input),
                            (uintptr_t)RSTRING_PTR(result), GRUBY_LIMIT, count};
    for (long i = 0; i < count; i++) {
        VALUE str = RARRAY_AREF(roots, i);
        frame->strings[i] = (native_string){(uintptr_t)RSTRING_PTR(str),
                                            RSTRING_LEN(str), !!OBJ_FROZEN(str)};
    }
    __wasi_ciovec_t vec = {(const uint8_t *)frame, size};
    __wasi_size_t written = 0;
    int err = __wasi_fd_write(GRUBY_NATIVE_FD, &vec, 1, &written);
    RB_GC_GUARD(roots);
    RB_GC_GUARD(storage);
    if (err || !written || written > GRUBY_LIMIT)
        rb_raise(rb_eRuntimeError, "native extension call failed");
    rb_str_set_len(result, written);
    return result;
}

// Each Wasm instance owns one VM. Every entry must go through CRuby's
// Asyncify trampoline, including shutdown (GC, exceptions and fibers).
extern int rb_wasm_rt_start(int (*)(int, char **), int, char **);
extern void register_stdlib(void);
static int started, active, script;
static VALUE scope;
static const char *code, *file;
static char *response;
static size_t length;

static int boot(int argc, char **argv) {
    RUBY_INIT_STACK;
    ruby_sysinit(&argc, &argv);
    if (ruby_setup()) return 0;
    int status;
    void *node = ruby_options(argc, argv);
    if (!ruby_executable_node(node, &status) || ruby_exec_node(node)) return 0;
    extern void Init_encdb(void), Init_transdb(void);
    Init_encdb();
    Init_transdb();
    register_stdlib();
    rb_define_singleton_method(rb_define_module("GrubyExtension"), "__native_call", native_call, 4);
    scope = rb_const_get(rb_cObject, rb_intern("TOPLEVEL_BINDING"));
    rb_gc_register_address(&scope);
    return 1;
}

uint64_t session_new(void) {
    if (started) return 0;
    started = 1;
    static char *args[] = {"gruby", "--disable=gems", "-EUTF-8", "-e",
                           "$stdout.sync = $stderr.sync = true", NULL};
    return active = rb_wasm_rt_start(boot, 5, args);
}

static VALUE evaluate(VALUE unused) {
    if (script) ruby_script(file);
    VALUE result = rb_funcall(scope, rb_intern("eval"), 2,
                              rb_utf8_str_new_cstr(code), rb_utf8_str_new_cstr(file));
    return script ? rb_str_new_cstr("") : rb_inspect(result);
}

static VALUE describe(VALUE exception) {
    if (rb_obj_is_kind_of(exception, rb_eSystemExit))
        return rb_obj_as_string(rb_funcall(exception, rb_intern("status"), 0));
    return rb_obj_as_string(rb_funcall(exception, rb_intern("full_message"), 0));
}

static int run(int argc, char **argv) {
    int state = 0;
    VALUE text = rb_protect(evaluate, Qnil, &state);
    char tag = 'v';
    if (state) {
        VALUE exception = rb_errinfo();
        tag = rb_obj_is_kind_of(exception, rb_eSystemExit) ? 'x' : 'e';
        rb_set_errinfo(Qnil);
        text = rb_protect(describe, exception, &state);
        rb_set_errinfo(Qnil);
        if (state) text = rb_str_new_cstr("Ruby exception");
    }
    length = RSTRING_LEN(text) + 1;
    response = malloc(length);
    if (!response) return 0;
    response[0] = tag;
    memcpy(response + 1, RSTRING_PTR(text), length - 1);
    RB_GC_GUARD(text);
    return 1;
}

char *session_eval(uint64_t h, const char *source, const char *filename, uint64_t mode, size_t *size) {
    if (!active || h != 1) return NULL;
    script = mode == 1;
    code = source;
    file = *filename ? filename : "(eval)";
    if (!rb_wasm_rt_start(run, 0, NULL)) return NULL;
    *size = length;
    return response;
}

static int shutdown_vm(int argc, char **argv) { return ruby_cleanup(0); }

int session_close(uint64_t h) {
    if (!active || h != 1) return -1;
    active = 0;
    return rb_wasm_rt_start(shutdown_vm, 0, NULL);
}
