import { executionLimits, managedSandbox } from "@sandbox-engines/core/sandbox";
import { createWasi, budget } from "@sandbox-engines/core/wasi";
import { createSession } from "./ruby.mjs";

export function instantiate(module, archive = null, options = {}) {
  if (
    !WebAssembly.Module.imports(module).some(
      (i) => i.module === "sandbox" && i.name === "tick",
    )
  )
    throw new Error("Use the metered ruby-worker.wasm");
  const limits = executionLimits(10_000_000, options.limits);
  const meter = budget(100_000_000);
  const host = createWasi(module, archive, meter, options.env, null, {
    mounts: options.mounts,
    outputBytes: limits.outputBytes,
    outputChunks: limits.outputChunks,
  });
  const instance = new WebAssembly.Instance(module, host.imports);
  host.wasi.initialize(instance);
  const session = createSession(instance, limits.interpreterResponseBytes);
  if (options.cwd !== undefined) {
    if (!options.cwd.startsWith("/") || options.cwd.includes("\0"))
      throw new Error("Invalid cwd");
    const path = Array.from(new TextEncoder().encode(options.cwd)).join(",");
    const result = session.eval("Dir.chdir([" + path + "].pack('C*'))");
    if (!result.ok) throw new Error(result.error);
  }
  return managedSandbox(true, limits, (code) => {
    meter.reset(limits.fuel);
    host.resetLogs();
    const result = session.eval(code);
    if (result.ok) return { ...result, ...host.output };
    return {
      ok: false,
      ...host.output,
      error: {
        name: result.exit === undefined ? "RubyError" : "SystemExit",
        message: result.error ?? "exit " + result.exit,
      },
    };
  });
}
