#!/usr/bin/env bash
# Run from the top level after make tools. Leave the wasm32 SDK intact.
set -eu
root=$PWD
src=$root/experimental/wasm64
sdk=$root/.wasmify/wasi-sdk
export PATH="$root/.wasmify/binaryen-version_130/bin:$root/.wasmify:$PATH"
work=$root/.wasmify/lp64
mkdir "$work"
cp *.sh *.c *.cc *.h *.py *.rb *.trans *.patch *.yaml *.json extensions.lock DISTRIBUTION.md LICENSE-* "$work/"
cp -R licenses "$work/"
cd "$work"
mkdir -p .wasmify/wasi-sdk/bin bridge rt resource/lib/wasm64-unknown-wasip1
git init -q libc
git -C libc fetch --depth 1 https://github.com/WebAssembly/wasi-libc.git bd443061336374f44a27e6330ebd07ef2cce2df1
git -C libc checkout -q FETCH_HEAD
git -C libc apply "$src/libc.patch"
git clone --depth 1 --branch llvmorg-22.1.0 --filter=blob:none --sparse https://github.com/llvm/llvm-project.git llvm
test "$(git -C llvm rev-parse HEAD)" = 4434dabb69916856b824f68a64b029c67175e532
git -C llvm sparse-checkout set compiler-rt/lib/builtins compiler-rt/cmake cmake/Modules libcxx/src libcxxabi/src libcxxabi/include
git -C llvm apply "$src/compiler-rt.patch"
cmake -S libc -B build -G Ninja -DTARGET_TRIPLE=wasm64-wasip1 \
    -DCMAKE_C_COMPILER="$sdk/bin/clang" -DCMAKE_AR="$sdk/bin/llvm-ar" \
    -DCMAKE_RANLIB="$sdk/bin/llvm-ranlib" -DBUILD_SHARED=OFF -DSETJMP=OFF
ninja -C build -j4
ln -s "$sdk/lib/clang/22/include" resource/include
cat >cc <<SCRIPT
#!/bin/sh
# Memory64 spills wider locals. Keep the setjmp layout consistent across objects.
exec "$sdk/bin/clang" -DWASM_SETJMP_STACK_BUFFER_SIZE=196608 -DWASM_SCAN_STACK_BUFFER_SIZE=262144 --target=wasm64-wasip1 --sysroot="$work/build/sysroot" -resource-dir="$work/resource" "\$@"
SCRIPT
cat >cxx <<SCRIPT
#!/bin/sh
exec "$sdk/bin/clang++" --target=wasm64-wasip1 --sysroot="$work/build/sysroot" -resource-dir="$work/resource" -isystem "$sdk/share/wasi-sysroot/include/wasm32-wasip1/c++/v1" -fno-exceptions -fno-rtti -O2 -I"$work" "\$@"
SCRIPT
chmod +x cc cxx
ln -s "$work/cc" .wasmify/wasi-sdk/bin/clang
ln -s "$work/cxx" .wasmify/wasi-sdk/bin/clang++
for tool in llvm-ar llvm-nm llvm-ranlib llvm-strip; do
    ln -s "$sdk/bin/$tool" .wasmify/wasi-sdk/bin/
done
"$sdk/bin/llvm-ar" t "$sdk/lib/clang/22/lib/wasm32-unknown-wasip1/libclang_rt.builtins.a" >objs
export ROOT="$PWD"
grep '\.c.obj$' objs|sed 's/\.obj$//'|xargs -P4 -n1 sh -c '"$ROOT/cc" -ffreestanding -O2 -c "$ROOT/llvm/compiler-rt/lib/builtins/$1" -o "$ROOT/rt/$1.o"' _
"$sdk/bin/llvm-ar" rcs resource/lib/wasm64-unknown-wasip1/libclang_rt.builtins.a rt/*.o
# Keep the compiler ABI and generated rbconfig in sync.
python3 - <<'PY'
from pathlib import Path
for name in ['build_gems.py', 'link.sh', 'pack_stdlib.py', 'config.sh']:
    p = Path(name)
    s = p.read_text().replace('wasm32-', 'wasm64-')
    s = s.replace('compile wasi_dup.c', 'compile -Ddup=__wrap_dup -Ddup2=__wrap_dup2 wasi_dup.c')
    p.write_text(s)
PY
cp "$src/link_reactor.sh" .
if test -f "$root/.wasmify/ruby-4.1.0.tar.xz"; then
    cp "$root/.wasmify/ruby-4.1.0.tar.xz" .wasmify/
fi
sed '/^bash config.sh/d' source.sh | bash -e
python3 - <<'PY'
from pathlib import Path
p = Path('ruby-src/wasm/machine_core.S')
p.write_text(p.read_text().replace('i32','i64'))
p = p.with_name('setjmp_core.S')
p.write_text(p.read_text().replace('(i32) -> (i32)', '(i64) -> (i32)')
             .replace('__stack_pointer, i32', '__stack_pointer, i64')
             .replace('i32, i32', 'i64, i32'))
PY
patch -s -d ruby-src -p1 < "$src/gc.patch"
patch -s -d ruby-src -p1 < "$src/string.patch"
export CC="$work/cc" LD="$work/cc"
# Preview 1 exports a dup3 stub returning ENOTSUP. Use the wrapped dup2.
ac_cv_func_dup3=no bash config.sh
bash bridge.sh
for file in new new_handler new_helpers verbose_abort string;do
./cxx -D_LIBCPP_BUILDING_LIBRARY -D_LIBCPP_HAS_NO_PRAGMA_SYSTEM_HEADER -std=c++23 -Illvm/libcxx/src -c "llvm/libcxx/src/$file.cpp" -o "bridge/$file.o"
done
./cxx -c bridge/api_bridge.cc -o bridge/api.o
./cxx -c binding.cc -o bridge/binding.o
python3 -B build_gems.py
PATH="$sdk/bin:$PATH" bash link.sh
GRUBY_WASI_SDK="$sdk" python3 pack_stdlib.py ruby-src
bash generate.sh
