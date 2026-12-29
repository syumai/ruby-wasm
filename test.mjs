import { WASI } from "node:wasi";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { createSession } from "./ruby.mjs";
const module = new WebAssembly.Module(readFileSync("ruby.wasm"));
function start() {
  const wasi = new WASI({ version: "preview1", returnOnExit: true });
  const instance = new WebAssembly.Instance(module, wasi.getImportObject());
  wasi.initialize(instance);
  return createSession(instance);
}
const a = start(),
  b = start();
assert.equal(a.eval("RUBY_VERSION").value, '"4.1.0"');
assert.equal(
  a.eval('require "json"; JSON.parse(JSON.generate([6,7])).reduce(:*)').value,
  "42",
);
assert.equal(a.eval("x = 40").value, "40");
assert.equal(b.eval("defined?(x)").value, "nil");
assert.equal(a.eval("x + 2").value, "42");
assert.match(a.eval('raise "oops"').error, /oops/);
assert.match(a.eval("if").error, /SyntaxError/);
assert.equal(a.eval("GC.start; x += 2").value, "42");
assert.equal(a.eval("class Foo; def self.n = 5; end; Foo.n").value, "5");
assert.equal(a.eval("Foo.n + x").value, "47");
assert.equal(
  a.eval("f=Fiber.new { Fiber.yield 41; 42 }; f.resume").value,
  "41",
);
assert.equal(a.eval("f.resume").value, "42");
assert.equal(a.eval("exit 7").exit, 7);
assert.equal(a.close(), 0);
assert.throws(() => a.eval("1"));
assert.equal(b.close(), 0);
const extensions = start();
assert.equal(
  extensions.eval('require "stringio"; StringIO.new("42").read.to_i').value,
  "42",
);
assert.equal(
  extensions.eval('require "zlib"; Zlib.inflate(Zlib.deflate("42")).to_i')
    .value,
  "42",
);
assert.equal(
  extensions.eval('"日本語".encode("UTF-16LE").bytesize').value,
  "6",
);
extensions.close();

// Simulate the synchronous Go hook and access CRuby's string buffer directly.
{
  const wasi = new WASI({ version: "preview1", returnOnExit: true });
  const imports = wasi.getImportObject();
  const write = imports.wasi_snapshot_preview1.fd_write;
  imports.wasi_snapshot_preview1.fd_write = (fd, vec, count, written) => {
    if (fd !== 0x47525542) return write(fd, vec, count, written);
    const mem = new DataView(vm.exports.memory.buffer);
    const word = (offset) => mem.getUint32(offset, true);
    assert.equal(count, 1);
    const frame = word(vec);
    assert.equal(word(vec + 4), 32 + 2 * 12);
    assert.equal(word(frame + 8), 7);
    assert.equal(word(frame + 28), 2);
    assert.equal(word(frame + 36), 131072);
    assert.equal(word(frame + 40), 0);
    assert.equal(word(frame + 52), 1);
    const ptr = word(frame + 32);
    assert.equal(mem.getUint8(ptr), 97);
    mem.setUint8(ptr, 98);
    mem.setUint8(word(frame + 20), 116);
    mem.setUint32(written, 1, true);
    return 0;
  };
  const vm = new WebAssembly.Instance(module, imports);
  wasi.initialize(vm);
  const session = createSession(vm);
  assert.equal(
    session.eval(`
      text = 'a' * 131072
      shared = text.dup.freeze
      result = GrubyExtension.__native_call('test', 7, '', [text, shared])
      [text.getbyte(0), shared.getbyte(0), result.getbyte(0)]
    `).value,
    "[98, 97, 116]",
  );
  session.close();
}
