import fs from "node:fs";
import http from "node:http";
import https from "node:https";
import next from "next";

const app = next({ dev: false, hostname: "127.0.0.1", port: 3421 });
await app.prepare();
const handle = app.getRequestHandler();
const server = process.env.RIM_TEST_CERT
  ? https.createServer({ cert: fs.readFileSync(process.env.RIM_TEST_CERT), key: fs.readFileSync(process.env.RIM_TEST_KEY) }, handle)
  : http.createServer(handle);
server.listen(3421, "127.0.0.1");
