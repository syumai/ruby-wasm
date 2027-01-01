# Experimental wasm64 CRuby

This target builds CRuby 4.1.0 with eight-byte pointers, longs and ssize_t.
BigDecimal 4.1.4 uses the guest's actual pointer width for its exponent
limits. The same extension sources and build recipe are used on both targets.

From the repository root, install CMake, Ninja and the usual build prerequisites,
including a host Ruby 4.1.0 on PATH. Run the following in a fresh checkout.

```sh
make tools
bash experimental/wasm64/build.sh
```

Use `.wasmify/lp64` as the SDK input to go-ruby's local runtime sync.
The build creates a fresh directory and refuses to overwrite an existing one.
The checked-in wasm32 reactor, worker and JavaScript bindings are unchanged.

## ABI

The reactor uses Memory64 and retains the 1 GiB memory ceiling. WASI
Preview 1 carries 32-bit addresses. The libc patch converts argument vectors,
environment entries, buffer vectors, preopens and size outputs at that boundary.
The target also needs 64-bit stack pointers in CRuby's Wasm assembly, a matching
atomic pointer operation in musl and an int comparison result in compiler-rt.
The native extension SDK must handle signed 64-bit exponents independently.

## Redistribution

In addition to the notices in DISTRIBUTION.md, include the [runtime notices](notices/)
when distributing this build. The build uses modified
[wasi-libc](https://github.com/WebAssembly/wasi-libc/tree/bd443061336374f44a27e6330ebd07ef2cce2df1)
and [LLVM 22.1.0](https://github.com/llvm/llvm-project/tree/4434dabb69916856b824f68a64b029c67175e532)
builtins and libc++ components. The adjacent patches record the local changes.

Binaryen Asyncify packs mixed i32 and i64 locals at four-byte boundaries.
The [CRuby GC patch](gc.patch) scans the spill buffer at both possible
alignments of an eight-byte VALUE. It uses memcpy for unaligned reads and
leaves the regular C stack scan unchanged. Without this change, allocating
under GC.stress can collect a live object held in a Wasm local.
