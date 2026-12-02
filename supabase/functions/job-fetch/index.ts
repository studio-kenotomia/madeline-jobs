// Job radar fetch relay. Some job sites refuse GitHub's servers; this function fetches
// a page for the radar from Supabase's network instead, so the Mac no longer has to be on.
// Auth: x-radar-token, checked by SHA-256 against job_radar.config (same token as job-radar).
// Only allow-listed job-site hosts can be fetched, GET or a JSON POST, with a size cap.
import postgres from "https://deno.land/x/postgresjs@v3.4.5/mod.js";

const sql = postgres(Deno.env.get("SUPABASE_DB_URL")!, { prepare: false, max: 1, idle_timeout: 20 });
const ALLOWED = [
  /(^|\.)skywalker\.gr$/, /(^|\.)dypa\.gov\.gr$/, /(^|\.)myworkdayjobs\.com$/, /(^|\.)kariera\.gr$/,
  /(^|\.)jobfind\.gr$/, /(^|\.)xe\.gr$/, /(^|\.)europa\.eu$/, /(^|\.)oraclecloud\.com$/,
  /(^|\.)careerjet\.gr$/, /(^|\.)indeed\.com$/, /(^|\.)ergasia\.gr$/, /(^|\.)diavgeia\.gov\.gr$/,
];
const MAX_BYTES = 4_000_000;
let tokenHash = "";

async function sha256(text: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(digest)].map(b => b.toString(16).padStart(2, "0")).join("");
}

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

Deno.serve(async (req: Request) => {
  if (req.method !== "POST") return json(405, { error: "POST only" });
  const token = req.headers.get("x-radar-token") ?? "";
  if (token.length < 20) return json(401, { error: "missing token" });
  if (!tokenHash) {
    const [config] = await sql`select token_hash from job_radar.config where id = 1`;
    tokenHash = config?.token_hash ?? "";
  }
  if (!tokenHash || tokenHash !== await sha256(token)) return json(401, { error: "bad token" });

  let body: Record<string, unknown> = {};
  try { body = await req.json(); } catch { return json(400, { error: "bad json" }); }
  let target: URL;
  try { target = new URL(String(body.url ?? "")); } catch { return json(400, { error: "bad url" }); }
  if (target.protocol !== "https:" || !ALLOWED.some(rule => rule.test(target.hostname))) return json(403, { error: "host not allowed" });

  const method = body.method === "POST" ? "POST" : "GET";
  const headers: Record<string, string> = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": String(body.accept ?? "text/html,application/json;q=0.9,*/*;q=0.8"),
    "Accept-Language": "el-GR,el;q=0.9,en;q=0.8",
  };
  let payload: string | undefined;
  if (method === "POST") {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body.body ?? {});
  }
  const started = Date.now();
  try {
    const response = await fetch(target, { method, headers, body: payload, redirect: "follow", signal: AbortSignal.timeout(45_000) });
    const buffer = new Uint8Array(await response.arrayBuffer());
    const text = new TextDecoder().decode(buffer.slice(0, MAX_BYTES));
    return json(200, { status: response.status, content_type: response.headers.get("content-type") ?? "", text, truncated: buffer.length > MAX_BYTES, ms: Date.now() - started });
  } catch (error) {
    return json(502, { error: String(error).slice(0, 300), ms: Date.now() - started });
  }
});
