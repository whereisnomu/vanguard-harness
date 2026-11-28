"use strict";

const { once } = require("node:events");
const { BrowserSession } = require("./browser.cjs");
const { inputSchema, isObject, validStep, MAX_ACTIONS } = require("./actions.cjs");

const MAX_FRAME = 64 * 1024;
const protocols = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const tool = {
  name: "browser_batch",
  description: "Run ordered accessible browser actions in the task's isolated loopback session.",
  inputSchema,
};

async function send(message) {
  if (!process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...message }) + "\n")) {
    await once(process.stdout, "drain");
  }
}

async function* frames(input) {
  let pending = Buffer.alloc(0);
  let oversized = false;
  for await (const chunk of input) {
    let start = 0;
    while (start < chunk.length) {
      const newline = chunk.indexOf(10, start);
      const end = newline === -1 ? chunk.length : newline;
      if (!oversized && pending.length + end - start <= MAX_FRAME) {
        pending = Buffer.concat([pending, chunk.subarray(start, end)]);
      } else {
        oversized = true;
      }
      if (newline === -1) break;
      yield oversized ? null : pending;
      pending = Buffer.alloc(0);
      oversized = false;
      start = newline + 1;
    }
  }
}

async function main() {
  const browser = new BrowserSession();
  let initialized = false;
  let stopping = false;
  const stop = () => {
    stopping = true;
    process.stdin.destroy();
  };
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
  process.stdout.on("error", stop);

  try {
    for await (const frame of frames(process.stdin)) {
      if (stopping) break;
      let request;
      try {
        if (frame === null) {
          await send({ id: null, error: { code: -32600, message: "Frame exceeds 65536 bytes" } });
          continue;
        }
        request = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(frame));
      } catch {
        await send({ id: null, error: { code: -32700, message: "Invalid JSON" } });
        continue;
      }
      if (!isObject(request) || request.jsonrpc !== "2.0" || typeof request.method !== "string"
          || ("id" in request && typeof request.id !== "string" && !Number.isSafeInteger(request.id))) {
        await send({ id: null, error: { code: -32600, message: "Invalid request" } });
        continue;
      }
      if (!("id" in request)) continue;
      const { id, method, params } = request;
      const result = (value) => send({ id, result: value });
      const error = (code, message) => send({ id, error: { code, message } });
      if (method === "initialize") {
        if (initialized || !isObject(params) || typeof params.protocolVersion !== "string") {
          await error(-32602, "Expected one initialize request with protocolVersion");
          continue;
        }
        initialized = true;
        await result({
          protocolVersion: protocols.includes(params.protocolVersion) ? params.protocolVersion : protocols[0],
          capabilities: { tools: {} },
          serverInfo: { name: "vanguard-fast-browser", version: "0.1.0" },
        });
      } else if (method === "ping") {
        await result({});
      } else if (!initialized) {
        await error(-32002, "Initialize the MCP session first");
      } else if (method === "tools/list") {
        await result({ tools: [tool] });
      } else if (method === "tools/call") {
        const args = params?.arguments;
        const actions = args?.actions;
        if (params?.name !== tool.name || !isObject(args) || Object.keys(args).length !== 1
            || !Array.isArray(actions) || actions.length < 1 || actions.length > MAX_ACTIONS
            || !actions.every(validStep)) {
          await error(-32602, "Expected 1–16 valid browser actions. See the browser_batch input schema.");
          continue;
        }
        let batch;
        try {
          batch = await browser.batch(actions);
        } catch (error) {
          batch = { error: error.message };
        }
        if (!stopping) {
          const { images = [], ...observation } = batch;
          await result({
            content: [{ type: "text", text: JSON.stringify(observation) }, ...images],
            ...(batch.error ? { isError: true } : {}),
          });
        }
      } else {
        await error(-32601, "Method not found");
      }
    }
  } catch (error) {
    if (!stopping) throw error;
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
