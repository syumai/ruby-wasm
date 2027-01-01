import { WASI } from "node:wasi";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import assert from "node:assert/strict";
import { createSession } from "./ruby.mjs";
const module = new WebAssembly.Module(readFileSync("ruby.wasm"));
function start(preopens = {}) {
  const wasi = new WASI({ preopens, version: "preview1", returnOnExit: true });
  const instance = new WebAssembly.Instance(module, wasi.getImportObject());
  wasi.initialize(instance);
  return createSession(instance);
}
const identity = start();
const ids = identity.eval(`
  GrubyExtension.__guest_identity(1001, 0)
  raise if GrubyExtension.respond_to?(:__guest_identity)
  [Process.uid, Process.euid, Process.gid, Process.egid]
`);
assert.equal(ids.value, "[1001, 1001, 1001, 1001]", ids.error);
const decimals = identity.eval(`
  require 'bigdecimal'
  require 'rbconfig/sizeof'
  raise unless RbConfig::SIZEOF['void*'] == 4
  x = BigDecimal('1e1000000000000')
  y = BigDecimal('1e-1000000000000')
  raise unless x.precision == 1000000000001 && y.scale == 1000000000000
  raise unless x.sub(y, 10) == x && x * y == 1
  raise unless BigDecimal(x.to_s).split == x.split
  [-> { x.to_s('F') }, -> { y.to_s('F') }, -> { x + y }, -> { x - y }].each do |op|
    begin
      op.call
      raise "expected oversized result to be rejected"
    rescue RangeError
    end
  end
  [x.exponent, y.exponent]
`);
assert.equal(decimals.value, "[1000000000001, -999999999999]", decimals.error);
identity.close();
const dir = mkdtempSync(join(tmpdir(), "ruby-wasm-"));
try {
  const db = start({ "/tmp": dir });
  assert.equal(db.eval("Process.uid").value, "0");
  const legacy = db.eval(`
    raise unless Encoding.find("ISO-8859-8-I") == Encoding::ISO_8859_8
    raise unless "שלום".encode("ISO-8859-8-I").encode("UTF-8") == "שלום"
    vi = "Ăn theo thuở, ở theo thời."
    bytes = vi.encode("Windows-1258")
    raise unless bytes.unpack1("H*") == "c36e207468656f20746875f5d22c20f5d2207468656f207468f5cc692e"
    raise unless bytes.encode("UTF-8") == vi
    converter = Encoding::Converter.new("CP1258", "UTF-8")
    text = bytes.bytes.map { |b| converter.convert(b.chr) }.join + converter.finish
    raise unless text == vi
    raise unless [97, 129, 0, 65].pack("C*").encode("UTF-8", "CP1258").codepoints == [97, 129, 0, 65]
    256.times do |b|
      byte = b.chr.force_encoding("CP1258")
      raise unless byte.encode("UTF-8").encode("CP1258") == byte
    end
    :ok
  `);
  assert.equal(legacy.value, ":ok", legacy.error);
  const result = db.eval(`
    require "dbm"
    require "fcntl"
    require "io/nonblock"
    require "digest/bubblebabble"
    require "digest/rmd160"
    raise unless Digest::RMD160.hexdigest("abc") == "8eb208f7e05d987a9b044a8e98c6b087f15a0bfc"
    raise unless Digest.bubblebabble("") == "xexax" && IO.method_defined?(:nonblock?)
    path = "/tmp/demo"
    DBM.open(path, 0666, DBM::WRCREAT) { |d| d["key"] = "value" }
    GC.start
    DBM.open(path, nil, DBM::READER) { |d| [d["key"], d.keys, d.size, Fcntl::O_ACCMODE.class] }
  `);
  assert.equal(result.value, '["value", ["key"], 1, Integer]', result.error);
} finally {
  rmSync(dir, { recursive: true, force: true });
}
// Exception unwinds used to leave the first receiver in a dead VM send
// slot scanned by the next GC. Only the live template should survive.
{
  const session = start();
  const result = session.eval(`
    class UnwindReceiver
      def step(*) = raise ArgumentError
    end
    def invoke(template)
      5.times do
        template.clone.step(1)
      rescue ArgumentError
      end
    end
    template = UnwindReceiver.new
    invoke(template)
    GC.start(full_mark: true, immediate_sweep: true)
    ObjectSpace.each_object(UnwindReceiver).to_a == [template]
  `);
  assert.equal(result.value, "true", result.error);
  session.close();
}
// A collection must finish relocation and repair references before the
// single WASI mutator resumes, even when lazy GC was requested.
{
  const session = start();
  const result = session.eval(`
    class KeptRecord < GrubyExtension::Record
      def initialize(values) = __record_init(values)
      def first = __record_field(0)
    end
    class KeptData < GrubyExtension::Data; end
    rows = Array.new(5000) { |i| ["item-" + i.to_s, {i => i}] }
    rows.reject!.with_index { |_, i| i.odd? }
    record = KeptRecord.new([rows.first])
    payload = GrubyExtension.__wrap(KeptData, "kept", "abc")
    suspended = Fiber.new { value = rows.last; Fiber.yield; value }
    suspended.resume
    stats = GC.verify_compaction_references(double_heap: true, toward: :empty)
    raise "no objects moved" unless stats[:moved].values.sum > 0
    raise unless stats == GC.latest_compact_info
    before = GC.stat(:compact_count)
    begin
      GC.auto_compact = true
      GC.start(full_mark: true, immediate_mark: false, immediate_sweep: false)
    ensure
      GC.auto_compact = false
    end
    raise unless GC.stat(:compact_count) > before
    GC.compact
    GC.verify_internal_consistency
    raise unless record.first.equal?(rows.first) && suspended.resume.equal?(rows.last)
    raise unless GrubyExtension.__tag(payload) == "kept"
    rows.each_with_index.all? { |(text, h), i| text == "item-" + (2*i).to_s && h[2*i] == 2*i }
  `);
  assert.equal(result.value, "true", result.error);
  assert.equal(session.eval("GC.compact; rows.size").value, "2500");
  session.close();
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
// Deep container comparisons save a separate Asyncify context at each level.
assert.equal(
  a.eval("x1 = []; x2 = []; 100.times { x1 = [x1]; x2 = [x2] }; x1 == x2").value,
  "true",
);
assert.equal(
  a.eval('"漢字".encode("Big5").encode("UTF-8") == "漢字"').value,
  "true",
);
assert.equal(
  a.eval("h1 = {}; h2 = {}; 99.times { |i| h1 = {i=>h1}; h2 = {i=>h2} }; h1 == h2").value,
  "true",
);
// Ripper sexp_raw represents statement lists as deeply nested pairs.
assert.equal(
  a.eval("x1 = []; x2 = []; 200.times { x1 = [:pair, x1]; x2 = [:pair, x2] }; x1 == x2").value,
  "true",
);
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
  extensions.eval(
    'n = 0; Zlib::Inflate.new.inflate(Zlib.deflate("a" * 70000)) { |chunk| n += chunk.bytesize }; n',
  ).value,
  "70000",
);
assert.equal(
  extensions.eval('"日本語".encode("UTF-16LE").bytesize').value,
  "6",
);
assert.equal(
  extensions.eval('"a&<b>".encode(xml: :text) == "a&amp;&lt;b&gt;"').value,
  "true",
);
assert.equal(
  extensions.eval(`
    require "cgi/escape.so"
    value = Object.new
    def value.to_str = "a%20b"
    CGI.method(:escapeURIComponent).source_location.nil? &&
      CGI.escapeURIComponent(value) == "a%2520b" &&
      CGI.unescapeURIComponent(value, Encoding::UTF_8) == "a b"
  `).value,
  "true",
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

{
  const guest = start();
  assert.equal(
    guest.eval(`
      class SampleData < GrubyExtension::Data; end
      begin
        GrubyExtension.__wrap(String, "invalid", "")
        raise "accepted unrelated class"
      rescue TypeError
      end
      obj = GrubyExtension.__wrap(SampleData, "sample", "abc")
      ary, hash = [], {}
      GrubyExtension.__replace(ary, [obj])
      GrubyExtension.__replace(hash, [:sample, ary])
      GC.start
      [GrubyExtension.__tag(hash[:sample][0]), ary.first.equal?(obj), obj.class]
    `).value,
    '["sample", true, SampleData]',
  );
  guest.close();
}

{
  const guest = start();
  assert.equal(
    guest.eval(`
      class Signature < GrubyExtension::Record
        def initialize(values) = __record_init(values)
        def [](index) = __record_field(index)
      end
      sig = Signature.new(["guest", 42])
      copy = sig.dup
      GC.start
      raise unless sig[0].equal?(copy[0])
      begin
        sig.send(:__record_init, [])
        raise "accepted reinitialization"
      rescue RuntimeError => error
        raise unless error.message == "record already initialized"
      end
      [-1, 2].each do |index|
        begin
          copy[index]
          raise "invalid field"
        rescue IndexError
        end
      end
      Ractor.make_shareable(sig)
      [sig[0], copy[1], sig[0].frozen?, Ractor.shareable?(sig)]
    `).value,
    '["guest", 42, true, true]',
  );
  guest.close();
}

// One native handler sees two separate heaps and may only borrow the
// payload until the current call returns.
function counterSession() {
  const wasi = new WASI({ version: "preview1", returnOnExit: true });
  const imports = wasi.getImportObject();
  const write = imports.wasi_snapshot_preview1.fd_write;
  imports.wasi_snapshot_preview1.fd_write = (fd, vec, count, written) => {
    if (fd !== 0x47525542) return write(fd, vec, count, written);
    const mem = new DataView(vm.exports.memory.buffer);
    const frame = mem.getUint32(vec, true);
    const ptr = mem.getUint32(frame + 32, true);
    assert.equal(mem.getUint32(frame + 36, true), 8);
    const next = mem.getBigUint64(ptr, true) + 1n;
    mem.setBigUint64(ptr, next, true);
    mem.setBigUint64(mem.getUint32(frame + 20, true), next, true);
    mem.setUint32(written, 8, true);
    return 0;
  };
  const vm = new WebAssembly.Instance(module, imports);
  wasi.initialize(vm);
  const guest = createSession(vm);
  assert.equal(guest.eval(`
    class Counter < GrubyExtension::Data; end
    @counter = GrubyExtension.__wrap(Counter, 'counter', [0].pack('Q<'))
    nil
  `).value, "nil");
  return guest;
}
{
  const one = counterSession(), two = counterSession();
  const increment = "GC.start; GrubyExtension.__native_call('counter', 0, '', [@counter]).unpack1('Q<')";
  assert.equal(one.eval(increment).value, "1");
  assert.equal(two.eval(increment).value, "1");
  two.close();
  assert.equal(one.eval(increment).value, "2");
  one.close();
}

// The WASI reactor has no background thread. The host advances one job per call.
const timers = start();
assert.equal(timers.eval(readFileSync("wasi_jobs.rb", "utf8")).error, undefined);
assert.equal(timers.eval(`
  [3,1,1].each_with_index do |at,i|
    WASI::Jobs.enqueue(at: at) { WASI::Jobs::Delivery.new(i.to_s) }
  end
  [0,1,2,2,3].map { |now| WASI::Jobs.tick(now) }
`).value, '[nil, "1", "2", nil, "0"]');
assert.equal(timers.eval("WASI::Jobs.size").value, "0");
assert.equal(start().eval("defined?(WASI::Jobs)").value, "nil");
assert.match(timers.eval("1025.times { WASI::Jobs.enqueue {} }").error, /queue full/);
timers.close();

const child = start();
assert.equal(child.eval("defined?($?) && $?").value, "nil");
assert.equal(child.eval(`
  s = GrubyExtension.__child_status(123, 17)
  [s.class, $?.equal?(s), s.pid, s.exitstatus, s.success?, s.to_i]
`).value, "[Process::Status, true, 123, 17, false, 4352]");
assert.match(child.eval("GrubyExtension.__child_status(42, 256)").error, /invalid child status/);
assert.equal(child.eval("$?.exitstatus").value, "17");
assert.equal(child.eval("GrubyExtension.__child_status(124, 0).success?").value, "true");
assert.equal(child.eval(`
  previous = $?
  canceled = GrubyExtension.__guest_status(125, -9)
  raise unless $?.equal?(previous) && canceled.signaled? && canceled.termsig == 9
  raise unless canceled.success?.nil? && canceled.exitstatus.nil?
  raise unless GrubyExtension.__exchange_status(nil).equal?(previous) && $?.nil?
  GrubyExtension.__exchange_status(canceled)
  $?.equal?(canceled)
`).value, "true");
assert.match(child.eval("GrubyExtension.__exchange_status(Object.new)").error, /Process::Status/);
assert.match(child.eval("GrubyExtension.__guest_status(1, -127)").error, /invalid guest status/);
child.close();

// Parent-side handles have no local worker thread. The default port is
// owned by the parent and must survive GC until dispatch.
{
  const guest = start().eval(`
    100.times do |i|
      handle = Ractor::Guest.__guest_handle("job")
      raise unless Ractor === handle && handle.name == "job" && Ractor.shareable?(handle)
      handle.default_port.send(i)
      GC.start if (i % 10).zero?
      raise unless handle.default_port.receive == i
      handle.default_port.close
    end
    GC.start
    Ractor.count
  `);
  assert.deepEqual(guest, { ok: true, value: "1" });
}

// The scalar bridge emits the identity protocol without temporary Ruby
// objects when the reply is nil or the first argument.
{
  const wasi = new WASI({ version: "preview1", returnOnExit: true });
  const imports = wasi.getImportObject();
  const write = imports.wasi_snapshot_preview1.fd_write;
  imports.wasi_snapshot_preview1.fd_write = (fd, vec, count, written) => {
    if (fd !== 0x47525542) return write(fd, vec, count, written);
    const memory = new DataView(vm.exports.memory.buffer);
    const word = (offset) => memory.getUint32(offset, true);
    const frame = word(vec), input = word(frame + 12), out = word(frame + 20);
    const bind = word(frame + 8) === 1;
    assert.equal(word(vec + 4), bind ? 44 : 32);
    assert.equal(word(frame + 28), bind ? 1 : 0);
    assert.equal(word(frame + 16), bind ? 27 : 7);
    assert.equal(memory.getUint8(input), 105);
    assert.equal(word(input + 1), 1);
    assert.equal(memory.getUint8(input + 5), 49);
    if (bind) {
      assert.equal(memory.getUint8(input + 7), 114);
      assert.equal(word(input + 12), 0);
      assert.equal(memory.getUint8(input + 17), 84);
      assert.equal(word(input + 22), 0);
      assert.equal(word(frame + 36), 5);
      assert.equal(memory.getUint8(word(frame + 32)), 104);
      memory.setUint8(out, 114);
      memory.setUint32(out + 1, 0, true);
      memory.setUint32(written, 5, true);
    } else {
      memory.setUint8(out, 110);
      memory.setUint32(written, 1, true);
    }
    return 0;
  };
  const vm = new WebAssembly.Instance(module, imports);
  wasi.initialize(vm);
  const session = createSession(vm);
  assert.deepEqual(session.eval(`
    def bind(a,b,c)
      return GrubyExtension.__native_scalar("probe".freeze,1,a,b,c) if GrubyExtension.respond_to?(:__native_scalar)
    end
    text = "hello".encode("ISO-8859-1")
    2.times.map do
      before = GC.stat(:total_allocated_objects)
      raise unless bind(1,1,text) == 1 && GrubyExtension.__native_scalar("probe".freeze,0,1).nil?
      GC.stat(:total_allocated_objects) - before
    end.last
  `), { ok: true, value: "0" });
}
