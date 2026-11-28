"use strict";

const http = require("node:http");
const net = require("node:net");
const { once } = require("node:events");

const LOOPBACK_AUTHORITY = /^(localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?$/i;
const HOP_HEADERS = [
  "connection", "proxy-connection", "keep-alive", "proxy-authenticate",
  "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade",
];

function loopbackURL(value) {
  if (typeof value !== "string" || value.length > 4096
      || /[\s\\\x00-\x1f\x7f]|%(?![\da-f]{2})/iu.test(value)) return;
  const authority = /^https?:\/\/([^/?#]+)/i.exec(value)?.[1];
  if (!authority || !LOOPBACK_AUTHORITY.test(authority)) return;
  try {
    const url = new URL(value);
    if (url.port !== "0") return url;
  } catch {
    return undefined;
  }
}

function endToEndHeaders(headers) {
  const result = { ...headers };
  const connectionFields = (headers.connection ?? "").toLowerCase().split(",").map(value => value.trim());
  for (const field of [...HOP_HEADERS, ...connectionFields]) delete result[field];
  return result;
}

function loopbackLookup(_hostname, options, callback) {
  const addresses = [{ address: "127.0.0.1", family: 4 }, { address: "::1", family: 6 }];
  if (options.all) callback(null, addresses);
  else callback(null, addresses[0].address, addresses[0].family);
}

function destination(url) {
  return {
    host: url.hostname.replace(/^\[|\]$/g, ""),
    port: Number(url.port || (url.protocol === "https:" ? 443 : 80)),
    // Never consult DNS or the system hosts file for localhost.
    lookup: loopbackLookup,
    autoSelectFamily: true,
  };
}

class OriginProxy {
  constructor() {
    this.sockets = new Set();
    this.server = http.createServer((request, response) => this.forward(request, response));
    this.server.on("connect", (request, socket, head) => this.connect(request, socket, head));
    this.server.on("upgrade", (_request, socket) => socket.destroy());
    this.server.on("connection", (socket) => {
      this.sockets.add(socket);
      socket.once("close", () => this.sockets.delete(socket));
    });
  }

  async open() {
    this.server.listen(0, "127.0.0.1");
    await once(this.server, "listening");
    return `http://127.0.0.1:${this.server.address().port}`;
  }

  select(origin) {
    if (this.origin === origin) return;
    this.origin = origin;
    for (const socket of this.sockets) socket.destroy();
  }

  allows(url) {
    return Boolean(url && this.origin && url.origin === this.origin
      && !(url.hostname !== "[::1]" && Number(url.port) === this.server.address()?.port));
  }

  forward(request, response) {
    const url = loopbackURL(request.url);
    if (!this.allows(url) || url.protocol !== "http:" || request.headers.upgrade) {
      request.destroy();
      return;
    }
    const upstream = http.request({
      ...destination(url),
      agent: false,
      method: request.method,
      path: url.pathname + url.search,
      headers: { ...endToEndHeaders(request.headers), host: url.host },
    }, (reply) => {
      const headers = endToEndHeaders(reply.headers);
      delete headers["alt-svc"];
      response.writeHead(reply.statusCode, headers);
      reply.on("error", () => response.destroy());
      reply.pipe(response);
    });
    response.on("close", () => upstream.destroy());
    upstream.on("error", () => response.destroy());
    upstream.setTimeout(10000, () => upstream.destroy());
    request.pipe(upstream);
  }

  connect(request, socket, head) {
    const url = LOOPBACK_AUTHORITY.test(request.url) && loopbackURL(`https://${request.url}`);
    if (!this.allows(url)) {
      socket.destroy();
      return;
    }
    const upstream = net.connect(destination(url));
    socket.on("error", () => upstream.destroy());
    socket.on("close", () => upstream.destroy());
    upstream.on("error", () => socket.destroy());
    upstream.on("close", () => socket.destroy());
    upstream.setTimeout(10000, () => upstream.destroy());
    upstream.once("connect", () => {
      socket.write("HTTP/1.1 200 Connection Established\r\n\r\n");
      if (head.length) upstream.write(head);
      socket.pipe(upstream).pipe(socket);
    });
  }

  async close() {
    this.select(undefined);
    for (const socket of this.sockets) socket.destroy();
    if (this.server.listening) {
      await new Promise((resolve) => this.server.close(resolve));
    }
  }
}

module.exports = { OriginProxy, loopbackURL };
