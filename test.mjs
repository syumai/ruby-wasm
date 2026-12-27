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
