import type { NextRequest } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const id = /^[\w-]{1,128}$/;
const errors = new Set([
  "stale_version",
  "stale_branch",
  "branch_mismatch",
  "session_not_found",
  "generation_not_found",
  "generation_in_progress",
  "generation_not_running",
  "plan_conflict",
  "retry_unavailable",
  "branch_not_found",
  "invalid_request",
  "no_public_intent",
  "idempotency_conflict",
  "request_id_conflict",
  "payload_too_large",
  "json_required",
  "intent_reversal",
  "missing_item",
  "unknown_world",
  "unknown_scenario",
  "unknown_genre",
  "invalid_acc_entry",
  "acc_cognition_invalidated",
  "builtin_world_protected",
  "invalid_world_pack",
  "scope_forbidden",
  "unpermitted_fact_leak",
  "private_thought_leak",
  "pronoun_mismatch",
]);

function match(parts: string[], method: string) {
  const [resource, session, area, name, action] = parts;
  if (parts.length === 1) {
    if (method === "GET") return resource === "health" || resource === "worlds" || resource === "sessions";
    if (method === "POST") return resource === "sessions" || resource === "worlds";
    return false;
  }
  if (parts.length === 2 && method === "GET" && resource === "knowledge" && session === "status") {
    return true;
  }
  if (parts.length === 2 && method === "GET" && resource === "acc" && session === "presets") {
    return true;
  }
  if (parts.length === 2 && method === "GET" && resource === "models" && session === "profiles") {
    return true;
  }
  if (parts.length === 2 && method === "GET" && resource === "config" && session === "policies") {
    return true;
  }
  if (resource === "worlds") {
    if (parts.length === 2 && method === "POST" && session === "import") return true;
    if (parts.length === 2 && method === "DELETE" && id.test(session)) return true;
    if (parts.length === 3 && method === "GET" && id.test(session) && area === "export") return true;
    return false;
  }
  if (resource !== "sessions") return false;
  if (parts.length === 2) {
    if (method === "POST") return session === "import";
    if (method === "GET" || method === "DELETE") return id.test(session);
    return false;
  }
  if (!id.test(session)) return false;
  if (method === "GET") {
    return (
      (parts.length === 3 &&
        (area === "inspector" ||
          area === "export" ||
          area === "acc" ||
          area === "presentation" ||
          area === "events")) ||
      (area === "generations" &&
        id.test(name) &&
        (parts.length === 4 || (parts.length === 5 && action === "stream")))
    );
  }
  if (method === "POST") {
    return (
      (parts.length === 3 &&
        (area === "turns" || area === "genre" || area === "acc" || area === "rename")) ||
      (parts.length === 4 && area === "acc" && name === "preview") ||
      (parts.length === 4 && area === "branches" && name === "switch") ||
      (parts.length === 5 &&
        area === "generations" &&
        id.test(name) &&
        (action === "retry" || action === "cancel" || action === "edit"))
    );
  }
  return false;
}

const cache = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };
const maxBody = 96_000;
function reject(status: number, code: string) {
  return Response.json({ detail: { code } }, { status, headers: cache });
}

function allowedOrigin(request: NextRequest): string | null {
  // Use only direct Host; never trust forwarded host/protocol headers.
  const host = request.headers.get("host");
  if (!host) return null;
  try {
    if (/^(?:127\.0\.0\.1|localhost)(?::[0-9]{1,5})?$/i.test(host)) {
      return new URL(`http://${host}`).origin;
    }
    const configured = process.env.RP_WEB_TAILNET_ORIGIN;
    if (!configured) return null;
    const tailnet = new URL(configured);
    if (
      tailnet.protocol !== "https:" ||
      !tailnet.hostname.endsWith(".ts.net") ||
      configured !== tailnet.origin
    )
      return null;
    return host.toLowerCase() === tailnet.host ? tailnet.origin : null;
  } catch {
    return null;
  }
}

function sameOrigin(request: NextRequest, expected: string) {
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "none" && site !== "same-origin") return false;
  const origin = request.headers.get("origin");
  return origin === null || origin === expected; // Same-origin GETs and CLI requests may omit Origin.
}

async function boundedBody(request: NextRequest): Promise<string | null> {
  const length = request.headers.get("content-length");
  if (length && /^\d+$/.test(length) && Number(length) > maxBody) return null;
  if (!request.body) return "";
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let size = 0;
  const chunks: string[] = [];
  while (true) {
    const { value, done } = await reader.read();
    if (done) return chunks.join("") + decoder.decode();
    size += value.byteLength;
    if (size > maxBody) {
      void reader.cancel().catch(() => {});
      return null;
    }
    chunks.push(decoder.decode(value, { stream: true }));
  }
}

async function proxy(request: NextRequest, context: RouteContext<"/api/v1/[...path]">) {
  const origin = allowedOrigin(request);
  if (!origin) return reject(403, "host_not_allowed");
  if (!sameOrigin(request, origin)) return reject(403, "origin_not_allowed");
  const { path } = await context.params;
  if (!match(path, request.method)) return reject(404, "not_found");
  const stream = path.at(-1) === "stream" && path.length === 5;
  try {
    let body: string | undefined;
    if (request.method === "POST") {
      if (
        request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase() !==
        "application/json"
      ) {
        return reject(415, "json_required");
      }
      const decoded = await boundedBody(request);
      if (decoded === null) return reject(413, "payload_too_large");
      body = decoded;
    }
    const backend = new URL(process.env.RP_BACKEND_URL || "http://127.0.0.1:8000");
    const url = new URL(`/api/v1/${path.map(encodeURIComponent).join("/")}`, backend);
    const scope = request.nextUrl.searchParams.get("scope");
    if (scope && /^(player|author|debug)$/.test(scope)) {
      url.searchParams.set("scope", scope);
    }
    const branchIdParam = request.nextUrl.searchParams.get("branch_id");
    if (branchIdParam && id.test(branchIdParam)) {
      url.searchParams.set("branch_id", branchIdParam);
    }
    const limitParam = request.nextUrl.searchParams.get("limit");
    if (limitParam && /^\d{1,3}$/.test(limitParam)) {
      url.searchParams.set("limit", limitParam);
    }
    const upstream = await fetch(url, {
      method: request.method,
      headers: stream
        ? { Accept: "text/event-stream" }
        : { Accept: "application/json", "Content-Type": "application/json" },
      body,
      cache: "no-store",
      redirect: "error",
      signal: stream
        ? request.signal
        : AbortSignal.any([request.signal, AbortSignal.timeout(15_000)]),
    });
    if (!upstream.ok) {
      const error = await upstream.json().catch(() => null);
      const code: unknown = error?.detail?.code;
      return reject(
        upstream.status,
        typeof code === "string" && errors.has(code) ? code : "request_failed"
      );
    }
    const contentType = upstream.headers.get("content-type") || "";
    if (stream) {
      if (!contentType.startsWith("text/event-stream") || !upstream.body)
        return reject(502, "invalid_response");
      return new Response(upstream.body, {
        headers: {
          "X-Content-Type-Options": "nosniff",
          "Content-Type": "text/event-stream; charset=utf-8",
          "Cache-Control": "no-cache, no-store, no-transform",
          "X-Accel-Buffering": "no",
        },
      });
    }
    if (!contentType.startsWith("application/json")) return reject(502, "invalid_response");
    return Response.json(await upstream.json(), { status: upstream.status, headers: cache });
  } catch {
    return reject(502, "backend_unavailable");
  }
}

export const GET = proxy;
export const POST = proxy;
export const DELETE = proxy;
