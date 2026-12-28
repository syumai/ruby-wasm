# ruby-wasm

**[Distribution and third-party licenses](DISTRIBUTION.md)**

Include the CRuby and linked library notices with Wasm downloads. The project’s [MIT license](LICENSE) covers its original code.

CRuby 4.1.0 as a WASI Preview 1 reactor. Each instance has one Ruby VM and
a persistent top-level binding. Create a fresh instance per REPL or tenant.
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

`ruby.wasm` has a 256 MiB memory ceiling and no fuel import. Supply a WASI
host, initialize the instance, then call `createSession(instance)` from
[ruby.mjs](ruby.mjs). Use `eval(code, filename)` and `close()`. The WASI host
receives stdout and stderr. Close runs Ruby cleanup. Use a separate host
limit for untrusted code. The [Go package and gruby](https://github.com/syumai/go-ruby)
use wasm2go's translated version of this module.

The [Wasmify service](proto/ruby.proto) has methods w_0_2 (new), w_0_1
(eval) and w_0_0 (close). The first byte of the eval result identifies
inspected value (v), exception message (e), or decimal exit status (x).
Mode 1 runs a script without inspecting the result. Inputs use UTF-8
strings without NUL. The handle is local to the instance.

## Build

Use Go 1.25+, Node 22+, npm, Python 3.12+, a host Ruby 3.4+ with development
tools, GNU make, curl, patch, tar and shasum. Run `make wasm` to download
and verify CRuby, compile libruby with wasi-sdk 31, generate the bridge
with Wasmify v0.8.0, link the reactor, apply Binaryen 130 Asyncify and
instrument the Worker copy. `make generate` translates the checked-in
reactor with protoc-gen-wasmify-go and wasm2go v0.9.1. The Go checkout
uses `make sync` to import that output.

The build follows [perl-wasm](https://github.com/goccy/perl-wasm)'s
embedding lifecycle and [Wasmify](https://github.com/goccy/wasmify)'s
protobuf bridge. CRuby's own cross-build handles its generated sources.
The final link uses CRuby's Asyncify runtime for stack scanning and Ruby
exceptions. [wasi.patch](wasi.patch) increases the Asyncify buffers used by
setjmp, GC and fibers. CRuby skips mprotect guard pages on WASI.

The selected libraries in [stdlib.py](stdlib.py) are registered lazily,
including the static JSON parser and generator. The full standard library,
dynamic native extensions, subprocesses and native threads are
outside this build. See [CRuby source](https://cache.ruby-lang.org/pub/ruby/4.1/ruby-4.1.0.tar.xz),
[licenses](licenses) and [Wasmify license](LICENSE.wasmify). The metering
script is adapted from sandbox-workers (MIT).

## Application extensions

The reactor also statically links StringIO, StringScanner, Date,
Digest (MD5, SHA-1 and SHA-2), BigDecimal, Psych with libyaml, Ripper,
Etc and zlib. Go's embedded filesystem supplies their Ruby
loaders, Monitor, Pathname and additional Ruby libraries. The standalone Worker image
contains only the Ruby sources listed in stdlib.py. The build also generates
the encoding registry and links selected UTF, single-byte and Japanese
encodings. Longer require chains use larger Asyncify buffers for setjmp,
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
The standard build includes msgpack 1.8.8 and sqlite3 2.12.0. SQLite uses
the amalgamation bundled in the gem, with dynamic extension loading and
native threads disabled. The scripts link the archives into the reactor,
register Init functions with CRuby and package Ruby sources and default
gem specifications. The host needs Python 3.12+ and Ruby with YAML support.
Set GRUBY_BASERUBY to an absolute host Ruby path if necessary.

After a full make wasm, update the lock file for a trusted gem and run
these commands with go-ruby checked out next to ruby-wasm.

```sh
../go-ruby/bin/gruby ext build -sdk .
make relink
make -C ../go-ruby generate
make -C ../go-ruby gruby
```

The first command alone builds the static libraries. Changing the linked
feature set requires regenerating the Wasm and Go artifacts. A gem requiring
extra C libraries needs an explicit cross-build recipe like SQLite in
[build_gems.py](build_gems.py). Shared objects built for the host cannot
be loaded into the guest. After regeneration check Go compiler flags and
rerun the benchmarks because function and package numbers can change.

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

Export the standard reactor notices with `python3 notices.py --strict > notices.txt`.
For a trusted application build use
`python3 notices.py /tmp/ruby-app/current --strict > app-notices.txt`.
Review any REVIEW.txt sections. Separately shipped application code,
assets and Go modules need their own notices.
