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

The reactor uses Memory64 and defaults to a 1 GiB memory ceiling. WASI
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

## Running LP64 workloads

The default memory ceiling is 1 GiB. Set `GRUBY_WASM64_MEMORY_GIB=3` when
running the build script to link a separate 3 GiB reactor for workloads
that allocate strings larger than INT_MAX. A caller must also request an
appropriate per-VM limit. WASI Preview 1 still uses 32-bit offsets.

Preview 1 libc exports a dup3 stub and rejects the F_DUPFD commands.
The configure override and header patch let CRuby use the guest dup and
dup2 wrappers. The Memory64 build also allocates 48 MiB for the C stack,
192 KiB per Asyncify jump buffer and 256 KiB for scanning locals. This
allows the nested array comparisons in Prism's Ripper tests to complete.
The buffers are finite. A separate 300-level comparison still trapped.

The [string patch](string.patch) lets CRuby resize an owned string buffer
when changing to an encoding with a wider terminator. The original copy
path remains in use for embedded, shared, externally owned and frozen
strings. An in-place resize can avoid holding two 2 GiB copies at once.
