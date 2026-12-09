import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

function resolveUpstreamBaseUrl(): string {
  const internal = process.env.INTERNAL_API_BASE_URL?.trim();
  if (internal) {
    return internal.replace(/\/+$/, "");
  }
  const pub = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (pub && /^https?:\/\//i.test(pub)) {
    return pub.replace(/\/+$/, "");
  }
  return "http://localhost:8000/api/v1";
}

async function proxyRequest(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const { path } = await context.params;
  const upstreamBase = resolveUpstreamBaseUrl();
  const targetUrl = new URL(`${upstreamBase}/${path.join("/")}`);
  targetUrl.search = request.nextUrl.search;

  const forwardHeaders = new Headers();
  const passthroughHeaderNames = [
    "accept",
    "authorization",
    "content-type",
    "cookie",
    "idempotency-key",
    "x-csrf-token",
    "x-request-id",
  ];
  for (const name of passthroughHeaderNames) {
    const val = request.headers.get(name);
    if (val) {
      forwardHeaders.set(name, val);
    }
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD";

  const upstreamResponse = await fetch(targetUrl.toString(), {
    method,
    headers: forwardHeaders,
    body: hasBody ? request.body : undefined,
    redirect: "manual",
    ...(hasBody ? { duplex: "half" } : {}),
  } as RequestInit);

  const responseHeaders = new Headers();
  const copyHeaderNames = ["content-type", "content-disposition", "cache-control", "x-request-id"];
  for (const name of copyHeaderNames) {
    const val = upstreamResponse.headers.get(name);
    if (val) {
      responseHeaders.set(name, val);
    }
  }

  if (typeof upstreamResponse.headers.getSetCookie === "function") {
    for (const cookie of upstreamResponse.headers.getSetCookie()) {
      responseHeaders.append("set-cookie", cookie);
    }
  } else {
    const singleCookie = upstreamResponse.headers.get("set-cookie");
    if (singleCookie) {
      responseHeaders.set("set-cookie", singleCookie);
    }
  }

  return new NextResponse(upstreamResponse.body, {
    status: upstreamResponse.status,
    statusText: upstreamResponse.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxyRequest;
export const POST = proxyRequest;
export const PUT = proxyRequest;
export const PATCH = proxyRequest;
export const DELETE = proxyRequest;
export const OPTIONS = proxyRequest;
