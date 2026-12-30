import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { instantiate } from "./worker.mjs";
const module = new WebAssembly.Module(readFileSync("ruby-worker.wasm"));
const s = instantiate(module);
assert.equal(s.stateful, true);
const r = await s.evaluate('x = 6; puts "こんにちは"; warn "err"; x');
assert.equal(r.stdout, "こんにちは\n");
assert.equal(r.stderr, "err\n");
assert.equal((await s.evaluate('raise "no"')).ok, false);
assert.deepEqual(await s.evaluate("x * 7"), {
  ok: true,
  value: "42",
  stdout: "",
  stderr: "",
});
assert.equal(
  (await s.evaluate('require "json"; JSON.generate([x])')).value,
  '"[6]"',
);
await assert.rejects(s.evaluate("loop {}"), /fuel/);
assert.equal(s.invalid, true);
s.close();

assert.throws(
  () => instantiate(new WebAssembly.Module(readFileSync("ruby.wasm"))),
  /metered/,
);
const other = instantiate(module, null, { limits: { outputBytes: 10 } });
assert.equal((await other.evaluate("defined?(x)")).value, "nil");
await assert.rejects(other.evaluate('puts "a" * 20'), /output/i);
assert.equal(other.invalid, true);
const withLib = instantiate(module, readFileSync("ruby-stdlib.zip"));
const parsed = await withLib.evaluate(
  'require "strscan"; StringScanner.new("42").scan_integer',
);
assert.equal(parsed.value, "42", JSON.stringify(parsed));
const size = await withLib.evaluate(
  'require "objspace"; ObjectSpace.memsize_of("x" * 1024) >= 1024',
);
const limits = await withLib.evaluate(
  'require "rbconfig/sizeof"; RbConfig::SIZEOF.fetch("long") == 4 && RbConfig::LIMITS.fetch("INT_MAX") == 2147483647',
);
assert.equal(limits.value, "true", JSON.stringify(limits));
assert.equal(size.value, "true", JSON.stringify(size));
const coverage = await withLib.evaluate(
  'require "coverage"; Coverage.start; Coverage.suspend; Coverage.resume; Coverage.result.is_a?(Hash)',
);
assert.equal(coverage.value, "true", JSON.stringify(coverage));
withLib.close();

const native = instantiate(module, readFileSync("ruby-stdlib.zip"));
const packed = await native.evaluate(
  'require "msgpack"; MessagePack.unpack([42].to_msgpack).first',
);
assert.equal(packed.value, "42", JSON.stringify(packed));
const db = await native.evaluate(
  "require 'sqlite3'; SQLite3::Database.new(':memory:').get_first_value('SELECT 42')",
);
assert.equal(db.value, "42", JSON.stringify(db));
const parser = await native.evaluate('require "racc/parser"; Racc::Parser.racc_runtime_type');
assert.equal(parser.value, '"c"', JSON.stringify(parser));
const password = await native.evaluate(
  'require "bcrypt"; h = BCrypt::Password.create("tea", cost: 4); $LOADED_FEATURES.include?("bcrypt_ext.so") && h == "tea" && !(h == "water")',
);
assert.equal(password.value, "true", JSON.stringify(password));
native.close();
