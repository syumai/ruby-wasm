"""Register selected CRuby sources as lazy static features in the reactor."""
from pathlib import Path

print('#include <ruby.h>')
print('extern void ruby_init_ext(const char *, void (*)(void));')
print('extern void Init_parser(void), Init_generator(void);')
features = ['json', 'json/version', 'json/common', 'json/ext', 'json/generic_object', 'json/ext/generator/state',
            'ostruct', 'prettyprint', 'pp', 'benchmark', 'tsort', 'shellwords',
            'forwardable', 'forwardable/impl', 'delegate', 'find']
for i, name in enumerate(features):
    root = 'ext/json/lib' if name.startswith('json') else 'lib'
    data = (Path('ruby-src') / root / (name + '.rb')).read_bytes()
    print(f'static void load_{i}(void) {{')
    print('static const char source[] = {')
    for start in range(0, len(data), 32):
        print(','.join(map(str, data[start:start+32])) + ',')
    print('0};')
    print('VALUE scope = rb_funcall(rb_const_get(rb_cObject, rb_intern("TOPLEVEL_BINDING")), rb_intern("dup"), 0);')
    print(f'rb_funcall(scope, rb_intern("eval"), 2, rb_utf8_str_new_cstr(source), rb_str_new_cstr("{name}.rb")); }}')
print('void register_stdlib(void) {')
print('ruby_init_ext("json/ext/parser.so", Init_parser);')
print('ruby_init_ext("json/ext/generator.so", Init_generator);')
for i, name in enumerate(features):
    print(f'ruby_init_ext("{name}.so", load_{i});')
print('}')
