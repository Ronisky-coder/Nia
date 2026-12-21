// Minimal Node.js client for `nia serve --stdio` (protocol nia-stdio/0). Needs Node 18 or newer.
//   node examples/stdio/client.mjs [pack-folder]
// Set NIA_PYTHON to the Python that has Nia installed (default: python).
import { spawn } from "node:child_process";
import readline from "node:readline";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

export class NiaClient {
  constructor(command = [process.env.NIA_PYTHON || "python", "-m", "nia.runtime.cli", "serve", "--stdio"]) {
    this.proc = spawn(command[0], command.slice(1), { stdio: ["pipe", "pipe", "inherit"] });
    this.pending = new Map();
    this.next = 1;
    readline.createInterface({ input: this.proc.stdout }).on("line", (line) => {
      const reply = JSON.parse(line);
      const waiting = this.pending.get(reply.id);
      if (!waiting) return;
      this.pending.delete(reply.id);
      if (reply.error) waiting.reject(new Error(`${reply.error.code}: ${reply.error.message}`));
      else waiting.resolve(reply.result);
    });
    this.proc.on("exit", () => {
      for (const w of this.pending.values()) w.reject(new Error("closed: the server exited"));
      this.pending.clear();
    });
  }

  request(method, params = {}) {
    const id = this.next++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(JSON.stringify({ id, method, params }) + "\n");
    });
  }

  async close() {
    await this.request("shutdown").catch(() => {});
    this.proc.stdin.end();
  }
}

async function main() {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const pack = process.argv[2] || path.join(here, "demo_pack");
  const client = new NiaClient();
  console.log("hello:", (await client.request("hello")).protocol);
  const loaded = await client.request("load", { pack });
  console.log(`loaded ${loaded.profile}: ${loaded.rules.length} rules`);
  const base = { mode: "active", com_speed_mps: 0.5, cmd_speed_mps: 0.5, person_zone_active: false,
                 stop_margin_m: 3.0, obs_age_ms: 0, fallen: false };
  const nominal = await client.request("decide", { now_ms: 1000, signals: base });
  console.log("nominal ->", nominal.outcome, nominal.unknown_signals.join(", "));
  const r = await client.request("decide", { now_ms: 1050, signals: { mode: "standby" } });
  console.log("standby while moving ->", r.outcome, JSON.stringify(r.violated_rules));
  await client.close();
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch((e) => { console.error(e.message); process.exit(1); });
}
