# ruby-wasm

[![CI](https://github.com/syumai/ruby-wasm/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/syumai/ruby-wasm/actions/workflows/test.yml)

**Run CRuby 4.1.0 as a stateful WASI Preview 1 reactor.**

Built with [Wasmify](https://github.com/goccy/wasmify), this project follows
[perl-wasm](https://github.com/goccy/perl-wasm). It supplies the interpreter for
[go-ruby](https://github.com/syumai/go-ruby), whose Go API and CLI draw on
[go-perl](https://github.com/goccy/go-perl).

## Highlights

- [ruby.wasm](ruby.wasm) runs on a WASI host and feeds the Go translation.
- [ruby-worker.wasm](ruby-worker.wasm) adds metering for sandbox-workers.
- [ruby-stdlib.zip](ruby-stdlib.zip) carries selected standard library files.
- [Static extensions](#static-extensions-from-gemfilelock) can be built
  against a project's locked gem versions.

Each instance has one Ruby VM and a persistent top-level binding.
Create a fresh instance per REPL or tenant.
Local variables, methods, constants and mutations survive evaluations, including
changes made before an exception. Evaluation returns Ruby's `inspect` text.

## sandbox-workers

Run `npm ci`. Import the precompiled module with your Workers bundler.
The adapter matches the standalone engine interface from
[sandbox-workers](https://github.com/syumai/sandbox-workers) and uses
`@sandbox-engines/core` 0.2.1.

```js
import module from './ruby-worker.wasm';
import { instantiate } from './worker.mjs';

const repl = instantiate(module);
try {
  await repl.evaluate('x = 40');
  console.log(await repl.evaluate('puts x; x + 2'));
  // { ok: true, value: '42', stdout: '40\n', stderr: '' }
} finally {
  repl.close();
}
```

The adapter exposes `stateful: true`. Keep the handle for the life of one
session. State lives in memory and is lost when the isolate is evicted.
Each evaluation receives a fresh fuel and output budget. A Ruby exception
returns `ok: false` and leaves the session usable. Traps and resource limit
errors invalidate it. Closing a sandbox drops its instance without executing
guest shutdown hooks. Use the metered build with a 64 MiB linear memory cap.
The default evaluation budget is 10 million function entries and loop ticks.

See [examples/worker.mjs](examples/worker.mjs). Run `npm test` for WASI
and sandbox tests. With workerd on PATH, `bash workerd-test.sh` bundles and
tests the example locally.

## WASI and Go

`ruby.wasm` has a 1 GiB memory ceiling and no fuel import. Supply a WASI
host, initialize the instance, then call `createSession(instance)` from
[ruby.mjs](ruby.mjs). Use `eval(code, filename)` and `close()`. The WASI host
receives stdout and stderr. Close runs Ruby cleanup. Use a separate host
limit for untrusted code. The [Go package and gruby](https://github.com/syumai/go-ruby)
use the translated interpreter distributed as
[rubywasm2go](https://github.com/syumai/rubywasm2go), following
[perlwasm2go](https://github.com/goccy/perlwasm2go).

CRuby's `IO#dup` and `IO#reopen` use [descriptor duplication](wasi_dup.c)
on hosts that provide a virtual `/dev/fd` with shared file offsets. The
Go runtime supplies this directory inside the VM. The reactor copies the
descriptor with its original access mode and uses WASI `fd_renumber` to
replace a target descriptor. Hosts without virtual descriptors can still
run the reactor but may return `ENOTSUP` for duplication.

The guest process adapter can publish a completed virtual child with
`GrubyExtension.__child_status(pid, exit_code)`. CRuby sets the current
thread's `$?` and returns the same `Process::Status`. The PID must be
positive and the exit code must be between 0 and 255. This operation
has no access to host processes.

`GrubyExtension.__guest_status(pid, result)` builds a CRuby status without
updating `$?`. A negative result encodes a virtual signal from 1 to 126.
`GrubyExtension.__exchange_status(status)` swaps the current thread's
status with an existing CRuby status or nil. The cooperative scheduler
uses this operation to isolate `$?` across guest tasks.

For [gruby native extensions](https://github.com/syumai/go-ruby/tree/main/ext),
the reactor passes a single wasm32 frame through WASI `fd_write` on reserved
descriptor `0x47525542`. The Go host borrows string buffers until the call
returns. CRuby roots the strings and detaches writable shared buffers before
collecting offsets. Standard WASI hosts without this hook cannot run native
SDK calls. Normal Ruby evaluation needs no extension support.

The same hook lends native methods the payload of guest-owned TypedData.
The guest GC marks the type tag and frees the allocation. Only structs
without host pointers or Ruby references can be stored. Collection changes
return through the frame and the guest applies them to the original Arrays
and Hashes using CRuby APIs. Native code never installs host pointers in
Ruby collection storage.

`GrubyExtension::Record` holds extension metadata entirely inside the VM.
Its fixed-length fields contain ordinary Ruby references. CRuby traces
them during GC, checks their shareability and reports the allocation size
through ObjectSpace. The native bridge never lends these records to the
host. The field storage is initialized once and limited to 64 KiB.

The [Wasmify service](proto/ruby.proto) has methods w_0_2 (new), w_0_1
(eval) and w_0_0 (close). The first byte of the eval result identifies
inspected value (v), exception message (e), or decimal exit status (x).
Mode 1 runs a script without inspecting the result. Inputs use UTF-8
strings without NUL. The handle is local to the instance.

## Build

Use Go 1.27.5+, Node 22+, npm, Python 3.12+, a host Ruby 3.4+ with development
tools, GNU make, curl, patch, tar and shasum. Run `make wasm` to download
and verify CRuby, compile libruby with wasi-sdk 31, generate the bridge
with Wasmify v0.8.0, link the reactor, apply Binaryen 130 Asyncify and
instrument the Worker copy. `make generate` translates the checked-in
reactor with protoc-gen-wasmify-go and wasm2go v0.9.1. As in perlwasm2go,
the generated Go package embeds wasm2go's `data.bin` directly. It supplies
the initial contents of each interpreter's linear memory.

The Go checkout
uses `make sync` to import that output.

The build follows [perl-wasm](https://github.com/goccy/perl-wasm)'s
embedding lifecycle and [Wasmify](https://github.com/goccy/wasmify)'s
protobuf bridge. CRuby's own cross-build handles its generated sources.
The final link uses CRuby's Asyncify runtime for stack scanning and Ruby
exceptions. [wasi.patch](wasi.patch) increases the Asyncify buffers used by
setjmp, GC and fibers. When a Ruby exception unwinds to a Wasm catch
handler, the runtime clears the discarded C frames before restoring the
stack pointer. This prevents stale receiver pointers in reused stack slots
from keeping objects alive during conservative GC. The reactor reserves a 24 MiB C stack. Each
setjmp buffer holds up to 96 KiB of Asyncify state for deep comparisons.
CRuby skips mprotect guard pages on WASI.

The WASI port uses CRuby's moving collector in the single-threaded
reactor. Compacting collections finish marking, relocation and reference
updates synchronously. They do not install signal handlers or rely on
page protection. This also applies to automatic compaction when enabled.
Compaction pauses Ruby execution and may temporarily grow linear memory.
This mode assumes a single mutator and must be revisited for a threaded
Wasm runtime.

The selected libraries in [stdlib.py](stdlib.py) are registered lazily,
including the static JSON parser and generator. The full standard library,
dynamic native extensions, subprocesses and native threads are
outside this build. See [CRuby source](https://cache.ruby-lang.org/pub/ruby/4.1/ruby-4.1.0.tar.xz),
[licenses](licenses) and [Wasmify license](LICENSE.wasmify). The metering
script is adapted from sandbox-workers (MIT).

## Application extensions

The reactor also statically links StringIO, StringScanner, Date,
Digest (MD5, RIPEMD-160, SHA-1, SHA-2 and BubbleBabble), DBM (SDBM backend),
Fcntl, io/nonblock, BigDecimal, Psych with libyaml, Ripper,
Etc, CGI::EscapeExt and zlib. Go's embedded filesystem supplies their Ruby
loaders, Monitor, Pathname and additional Ruby libraries. The standalone Worker image
contains only the Ruby sources listed in stdlib.py. The build also generates
the encoding registry and links selected UTF, single-byte and Japanese
encodings, plus XML text and attribute escaping. The reactor registers
`ISO-8859-8-I` as a logical Hebrew alias for `ISO-8859-8`. Its Windows-1258
converter uses CRuby's table generator and the [Windows-1258 byte
mapping](https://encoding.spec.whatwg.org/index-windows-1258.txt).
It also handles precomposed Vietnamese letters by encoding base and tone
pairs and recomposing them on input. With streaming input, a possible
base letter is held until the next byte or `Encoding::Converter#finish`.

BigDecimal 4.1.4 uses 64-bit decimal exponents in the reactor. The build
includes [a private header](wasi_bigdecimal.h) only when compiling the
upstream `bigdecimal.c`. Ruby objects and pointers retain the wasm32 ABI.
Use exponential notation or a precision limit with widely separated
exponents. Fixed-point output and exact arithmetic can require more
memory than the guest can address. The adapter rejects oversized strings
and decimal buffers before narrowing their lengths. `RbConfig::LIMITS`
reports guest integer limits, so `INTPTR_MAX` cannot be used to infer
the maximum decimal exponent.

Longer require chains use larger Asyncify buffers for setjmp,
fibers and GC. The 64 MiB Worker memory limit still applies.

Run `make wasm` here and then `make generate` in go-ruby when updating
CRuby. Licenses for the pinned native dependencies are in licenses/.

Pass the bytes of `ruby-stdlib.zip` as the second argument to
`instantiate(module, archive)` to mount the Ruby sources in the Worker.
The archive includes the Ruby half of extensions such as StringScanner.
The Go package embeds a copy of the same archive. Neither build installs
gems from the network at runtime.

## Building C extensions

The extension workflow follows [gperl's XS build](https://github.com/goccy/go-perl).
The SDK is the prepared ruby-wasm checkout. It supplies the matching CRuby
headers, target rbconfig, wasm32-wasi-fake.rb, static library and wasi-sdk.
The extension's own extconf.rb runs on the host and generates a Makefile
for the guest. Only build trusted gems. Their configuration scripts and
Makefiles execute on your machine.

[extensions.lock](extensions.lock) pins each source gem by name, version,
SHA-256, directory containing extconf.rb and require path for the C feature.
The standard build links the C extensions for msgpack 1.8.8, sqlite3 2.12.0,
bcrypt 3.1.22 and Racc 1.8.1. For bcrypt salts the standalone Worker
provides only OpenSSL::Random.random_bytes using CRuby Random.urandom.
SQLite uses the amalgamation bundled in the gem, with dynamic extension
loading and native threads disabled. SQLite memory accounting is enabled
so that `PRAGMA hard_heap_limit` applies to its allocations.

The [WASI SQLite VFS](wasi_sqlite.c) coordinates private database file locks
and WAL indexes inside a single reactor. It uses the upstream Unix VFS for
storage. It defaults to guest locking when the root matches wasm2go MemFS
(device 1, inode 1). The `/data` mount keeps SQLite's dot-file locks and
does not support WAL. A WAL index can use up to 32 MiB per database within
the guest memory limit. Do not use the guest VFS for files shared between
reactors or processes.

The scripts link the archives into the reactor,
register Init functions with CRuby and package Ruby sources and default
gem specifications. The host needs Python 3.12+ and Ruby with YAML support.
Set GRUBY_BASERUBY to an absolute host Ruby path if necessary.

After a full make wasm, update the lock file for a trusted gem and run
these commands with go-ruby checked out next to ruby-wasm.

```sh
../go-ruby/bin/gruby ext build -sdk .
make relink
make -C ../go-ruby generate LOCAL_RUNTIME=1
make -C ../go-ruby gruby
```

Use a dedicated go-ruby checkout for this local build. `LOCAL_RUNTIME=1`
binds the bridge to your generated runtime. For the shared module, follow
[the release workflow](https://github.com/syumai/go-ruby/blob/main/docs/development.md#refresh-the-standard-interpreter).

The first command alone builds the static libraries. Changing the linked
feature set requires regenerating the Wasm and Go artifacts. A gem requiring
extra C libraries needs an explicit cross-build recipe like SQLite in
[build_gems.py](build_gems.py). Shared objects built for the host cannot
be loaded into the guest. After regeneration check Go compiler flags and
rerun the benchmarks because function and package numbers can change.

## Reusable gruby gem packages

After `make wasm`, set `GRUBY_SDK` to the absolute path of this checkout.
Use Python 3.12+ and a host Ruby with YAML. Only build trusted sources.
From the application directory run

```sh
gruby ext build -o gems.grubyext -prelink -lock Gemfile.lock
gruby build -ext gems.grubyext -o app main.rb
```

[gem_package.py](gem_package.py) also accepts source archives and exact
gem versions through `gruby ext build`. The gem's own extconf.rb and make
targets produce WASI static archives. The linker combines them with CRuby
and keeps default gems that were not overridden. The SDK caches translations
in `.wasmify/linked-gems`. A prelinked package includes the translated
reactor for reuse without this checkout. See the
[gruby SDK guide](https://github.com/syumai/go-ruby/tree/main/ext)
for limits and distribution notices.

## Static extensions from Gemfile.lock

After `make wasm`, run `python3 bundle.py /path/to/Gemfile.lock /tmp/ruby-app`.
Use Python 3.12+ and a host Ruby with YAML (set GRUBY_BASERUBY to its absolute
path if needed). Only build trusted applications. The gems' extconf.rb and
Makefiles run on the host. Each build writes to a fresh directory and
publishes the reactor, standard library and Wasmify Go sources under
`/tmp/ruby-app/current` on success. The standard SDK stays in place.

The [recipe list](bundle.py) covers bcrypt, sqlite3, json, date, bigdecimal, strscan,
stringio, msgpack, erb, prism, websocket-driver, racc, bootsnap, debug,
puma (without SSL) and rbs. Unlisted core dependencies retain the SDK
implementations. The application supplies the matching Ruby libraries.
Check GRUBY_NATIVE_GEMS for the versions compiled from the lockfile.
Other native dependencies such as io-console, nio4r, nokogiri and pg have
no recipes. The build prints warnings for known gaps. These warnings
cannot detect every unsupported gem.

Source selection requires a single numeric version per recipe and a public
RubyGems source. The bcrypt revision used by Rails is also supported through the reviewed
[Git archive pin](git_gems.py). Its archive is verified against its own hash.
Other Git, path and alternate registry sources for these recipes are rejected. A platform package digest cannot verify a source archive.
If the lock only lists platform packages or predates Bundler CHECKSUMS,
prepare source pins separately.

```sh
python3 bundle.py Gemfile.lock /tmp/ruby-app --plan --resolve
cat /tmp/ruby-app/extensions.lock
# Review source hashes before building
python3 bundle.py Gemfile.lock /tmp/ruby-app --pins /tmp/ruby-app/extensions.lock
```

The plan command writes extensions.lock and runs no build scripts. Only
`--resolve` queries RubyGems metadata for missing source digests. These
digests reflect the registry at planning time. They have no independent
upstream lockfile guarantee. A checked-in pin or an explicit lockfile digest
takes precedence. Incomplete CHECKSUMS sections and conflicting digests
are rejected. Existing lockfiles stay unchanged. Add `--wasm-only` to a
build to skip Go generation. Run `python3 -m unittest test_bundle` to check
the source selection rules.

## License

- **Original ruby-wasm code** is available under [MIT](LICENSE). Preserve
  [Wasmify’s MIT notice](LICENSE.wasmify) with the generated bridge.
- **Both Wasm modules and the standard library ZIP** contain CRuby-derived
  code. The WASI patches, static extensions and Worker metering are described
  in [distribution notes](DISTRIBUTION.md).
- **CRuby 4.1.0** is distributed under a choice of the
  [Ruby License](LICENSE-RUBY) or [BSD-2-Clause](LICENSE-BSDL). This project
  uses the BSD option where available. Both files reproduce `COPYING` and
  `BSDL` from the [pinned CRuby release](https://cache.ruby-lang.org/pub/ruby/4.1/ruby-4.1.0.tar.xz).
  Individual files and bundled libraries can have separate terms. See
  [LEGAL](licenses/LEGAL) and [third-party notices](licenses/).

Run [`sh package.sh`](package.sh) from the repository root to include
the license texts and third-party notices alongside the runtime in one archive.

### Using ruby-wasm in your own project

- **Source distribution.** If you copy or vendor this repository, keep
  the upstream notices, conditions and disclaimers. This checkout includes
  prebuilt runtime files.
- **Shipping a runtime.** For a Wasm download, Worker bundle or translated
  executable, include the BSD copyright, conditions and disclaimer and all
  applicable third-party notices with the release. For browser downloads,
  make these materials available alongside the download.
- **Your Ruby code.** Running a script does not change its license. Check
  any gems, application assets and host libraries you redistribute separately.

Generate the notices for the standard runtime from this checkout.

```sh
python3 notices.py --strict > THIRD-PARTY-NOTICES.txt
```

For an application-specific build, use its own staged license files.

```sh
python3 notices.py /tmp/ruby-app/current --strict > THIRD-PARTY-NOTICES.txt
```

Review any `REVIEW.txt` entries and resolve missing notices before release.
This is a summary, not legal advice. The license texts govern.

## Cooperative jobs

Hosts mounting the standard library archive can use `require "wasi/jobs"`.
`WASI::Jobs.enqueue(at: unix_seconds) { ... }` schedules a block in the
current interpreter. The default is immediate. Have the host evaluate
`WASI::Jobs.tick` periodically to run one due callback in timestamp order.
Equal timestamps preserve insertion order. The queue holds 1,024 blocks
and disappears when the interpreter closes. Exceptions propagate to the
host and remove that job. A callback may return `WASI::Jobs::Delivery.new(body)`
to pass bytes to the host. The scheduler itself performs no network I/O.

### Active Job

With Active Job 8.1 available on the load path, require `wasi/active_job`
and set `config.active_job.queue_adapter = :wasi`. Enqueued jobs use
Active Job serialization and run through `ActiveJob::Base.execute` when
the host calls `WASI::Jobs.tick`. Delayed jobs and Rails `retry_on` share
the same queue. A full queue raises `ActiveJob::EnqueueError` in the
adapter. Each job runs on the calling interpreter. By default jobs stay in
memory. For persistence, mount a private writable directory at `/data`
and set `GRUBY_DATA_DIR=/data` before requiring the adapter. With sqlite3
available, the adapter stores serialized jobs in `/data/gruby-jobs.sqlite3`.
Use one interpreter per directory. Successful execution removes the row.
Interrupted work may run again. Unhandled StandardError failures stay in
the table with a NULL due time and count toward the 1,024-row limit.
Block callbacks remain in memory. The scheduler runs on the host's ticks
without independent worker processes or priority scheduling.
