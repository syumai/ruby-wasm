// Pass a fresh WASI-initialized reactor. No dynamic compilation or Node APIs.
const encoder = new TextEncoder(),
  decoder = new TextDecoder();
function field(tag, str) {
  if (str.includes("\0")) throw new Error("NUL in Ruby input");
  const data = encoder.encode(str);
  const prefix = [tag];
  let n = data.length;
  while (n >= 128) {
    prefix.push((n & 127) | 128);
    n >>>= 7;
  }
  prefix.push(n);
  return [Uint8Array.from(prefix), data];
}

export function createSession(instance, maxResponse = Infinity) {
  const e = instance.exports;
  function call(method, parts) {
    const size = parts.reduce((n, p) => n + p.length, 0);
    const ptr = size ? e.wasm_alloc(size) : 0;
    if (size && !ptr) throw new Error("Ruby allocation failed");
    let offset = ptr;
    const memory = new Uint8Array(e.memory.buffer);
    for (const part of parts) {
      memory.set(part, offset);
      offset += part.length;
    }
    const packed = method(ptr, size);
    e.wasm_free(ptr);
    const out = Number(BigInt.asUintN(64, packed) >> 32n);
    try {
      const length = Number(packed & 0xffffffffn);
      if (length > maxResponse)
        throw new Error("Interpreter response limit exceeded");
      return new Uint8Array(e.memory.buffer, out, length).slice();
    } finally {
      e.wasm_free(out);
    }
  }
  e.wasm_init();
  const handle = call(e.w_0_2, []);
  if (handle[0] !== 8 || handle[1] !== 1)
    throw new Error("Ruby initialization failed");
  let closed = false;
  function invoke(method, fields = []) {
    if (closed) throw new Error("Ruby session closed");
    closed = true; // Poison the session on traps.
    const bytes = call(method, [handle, ...fields]);
    let pos = 1,
      len = 0,
      shift = 0;
    do {
      if (shift > 28 || pos >= bytes.length)
        throw new Error("Invalid Ruby result");
      len += (bytes[pos] & 127) * 2 ** shift;
      shift += 7;
    } while (bytes[pos++] & 128);
    if (bytes[0] !== 10 || len !== bytes.length - pos)
      throw new Error("Invalid Ruby result");
    closed = false;
    return decoder.decode(bytes.subarray(pos));
  }
  return {
    eval(source, filename = "(eval)") {
      const result = invoke(e.w_0_1, [
        ...field(18, source),
        ...field(26, filename),
      ]);
      const text = result.slice(1);
      switch (result[0]) {
        case "v":
          return { ok: true, value: text };
        case "e":
          return { ok: false, error: text };
        case "x":
          return { ok: false, exit: Number(text) };
        default:
          throw new Error("Unknown Ruby response");
      }
    },
    close() {
      if (closed) return 0;
      const status = Number(invoke(e.w_0_0));
      closed = true;
      return status;
    },
  };
}
