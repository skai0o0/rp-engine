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
  "invalid_model_profile",
  "scope_forbidden",
  "unpermitted_fact_leak",
  "private_thought_leak",
  "pronoun_mismatch",
  "unsafe_asset",
  "invalid_asset_id",
  "invalid_asset_type",
  "invalid_entity_id",
  "invalid_asset_source",
  "asset_not_found",
  "plugin_disabled",
  "insufficient_points",
  "prerequisite_missing",
  "insufficient_currency",
  "unknown_recipe",
  "unknown_skill",
  "already_unlocked",
  "invalid_plugin_action",
]);

const assetIdRe = /^[a-zA-Z0-9_.-]{2,64}$/;
const assetFilterRe = /^[a-zA-Z0-9_.-]{1,64}$/;

function match(parts: string[], method: string) {
  const [resource, session, area, name, action] = parts;
  if (resource === "assets") {
    if (parts.length === 1 && (method === "GET" || method === "POST")) return true;
    if (parts.length === 2 && method === "DELETE" && assetIdRe.test(session)) return true;
    if (parts.length === 3 && method === "GET" && session === "files" && assetIdRe.test(area)) {
      return true;
    }
    return false;
  }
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
  if (parts.length === 2 && resource === "models" && session === "profiles") {
    return method === "GET" || method === "POST";
  }
  if (parts.length === 2 && method === "GET" && resource === "config" && session === "policies") {
    return true;
  }
  if (resource === "community") {
    if (parts.length === 2 && method === "GET" && session === "worlds") return true;
    if (parts.length === 4 && method === "POST" && session === "worlds" && id.test(area) && name === "install") {
      return true;
    }
    return false;
  }
  if (resource === "worlds") {
    if (parts.length === 2 && method === "POST" && session === "import") return true;
    if (parts.length === 2 && method === "DELETE" && id.test(session)) return true;
    if (parts.length === 3 && method === "GET" && id.test(session) && area === "export") return true;
    if (parts.length === 3 && method === "POST" && id.test(session) && area === "publish") return true;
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
          area === "events" ||
          area === "replay")) ||
      (area === "generations" &&
        id.test(name) &&
        (parts.length === 4 || (parts.length === 5 && action === "stream")))
    );
  }
  if (method === "POST") {
    return (
      (parts.length === 3 &&
        (area === "turns" || area === "genre" || area === "acc" || area === "rename" || area === "plugins")) ||
      (parts.length === 4 && area === "plugins" && name === "action") ||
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
const maxAssetBody = 512_000;
const maxModelBody = 512;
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

async function boundedBody(request: NextRequest, limit: number = maxBody): Promise<string | null> {
  const length = request.headers.get("content-length");
  if (length && /^\d+$/.test(length) && Number(length) > limit) return null;
  if (!request.body) return "";
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let size = 0;
  const chunks: string[] = [];
  while (true) {
    const { value, done } = await reader.read();
    if (done) return chunks.join("") + decoder.decode();
    size += value.byteLength;
    if (size > limit) {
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
  const isModelProfiles = path.length === 2 && path[0] === "models" && path[1] === "profiles";
  const isAssetUpload = request.method === "POST" && path.length === 1 && path[0] === "assets";
  const isAssetFile =
    request.method === "GET" && path.length === 3 && path[0] === "assets" && path[1] === "files";
  try {
    let body: string | undefined;
    if (request.method === "POST") {
      if (
        request.headers.get("content-type")?.split(";", 1)[0].trim().toLowerCase() !==
        "application/json"
      ) {
        return reject(415, "json_required");
      }
      const limit = isAssetUpload ? maxAssetBody : isModelProfiles ? maxModelBody : maxBody;
      const decoded = await boundedBody(request, limit);
      if (decoded === null) return reject(413, "payload_too_large");
      body = decoded;
    }
    const backend = new URL(process.env.RP_BACKEND_URL || "http://127.0.0.1:8000");
    const url = new URL(`/api/v1/${path.map(encodeURIComponent).join("/")}`, backend);
    const scope = request.nextUrl.searchParams.get("scope");
    if (scope && /^(player|author|debug)$/.test(scope)) {
      url.searchParams.set("scope", scope);
    } else if (isModelProfiles && scope !== null) {
      return reject(422, "invalid_request");
    }
    const branchIdParam = request.nextUrl.searchParams.get("branch_id");
    if (branchIdParam && id.test(branchIdParam)) {
      url.searchParams.set("branch_id", branchIdParam);
    }
    if (path.length === 3 && path[0] === "worlds" && path[2] === "export") {
      const version = request.nextUrl.searchParams.get("version");
      if (version !== null) {
        if (!/^(0|[1-9][0-9]{0,5})(\.(0|[1-9][0-9]{0,5})){2}$/.test(version)) {
          return reject(422, "invalid_request");
        }
        url.searchParams.set("version", version);
      }
    }
    const limitParam = request.nextUrl.searchParams.get("limit");
    if (limitParam && /^\d{1,3}$/.test(limitParam)) {
      url.searchParams.set("limit", limitParam);
    }
    const worldIdParam = request.nextUrl.searchParams.get("world_id");
    if (worldIdParam && assetFilterRe.test(worldIdParam)) {
      url.searchParams.set("world_id", worldIdParam);
    }
    const entityIdParam = request.nextUrl.searchParams.get("entity_id");
    if (entityIdParam && assetFilterRe.test(entityIdParam)) {
      url.searchParams.set("entity_id", entityIdParam);
    }
    const upstream = await fetch(url, {
      method: request.method,
      headers: stream
        ? { Accept: "text/event-stream" }
        : isAssetFile
          ? { Accept: "*/*" }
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
    if (isAssetFile) {
      const normalizedCt = contentType.toLowerCase();
      if (
        (!normalizedCt.startsWith("image/png") &&
          !normalizedCt.startsWith("image/jpeg") &&
          !normalizedCt.startsWith("image/webp") &&
          !normalizedCt.startsWith("image/svg+xml")) ||
        !upstream.body
      ) {
        return reject(502, "invalid_response");
      }
      return new Response(upstream.body, {
        status: upstream.status,
        headers: {
          "Content-Type": contentType,
          "Cache-Control": "no-store",
          "X-Content-Type-Options": "nosniff",
          "Content-Security-Policy": "sandbox",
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
