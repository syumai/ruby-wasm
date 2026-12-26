#include <ruby.h>
#include <ruby/encoding.h>
#include <stdint.h>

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
    // Mirror miniinit.c for the three statically linked encodings.
    extern void rb_encdb_declare(const char *);
    extern int rb_encdb_alias(const char *, const char *);
    rb_encdb_declare("ASCII-8BIT");
    rb_encdb_declare("US-ASCII");
    rb_encdb_declare("UTF-8");
    rb_encdb_alias("BINARY", "ASCII-8BIT");
    rb_encdb_alias("ASCII", "US-ASCII");
    register_stdlib();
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
