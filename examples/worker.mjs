import module from "../ruby-worker.wasm";
import { instantiate } from "../worker.mjs";

// One session per request. Never share a guest between unrelated users.
export default {
  async fetch() {
    const session = instantiate(module);
    try {
      await session.evaluate("n = 40");
      return Response.json(await session.evaluate("puts n; n + 2"));
    } finally {
      session.close();
    }
  },
  async test() {
    const response = await this.fetch();
    const result = await response.json();
    if (!result.ok || result.value !== "42" || result.stdout !== "40\n")
      throw new Error(JSON.stringify(result));
  },
};
