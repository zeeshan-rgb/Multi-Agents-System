import { type NextRequest, NextResponse } from "next/server";

/**
 * Passes /api requests to the API, so the browser only ever talks to this origin and the session
 * cookie stays first-party. This is not a rewrite in next.config.ts because those are fixed at build
 * time, and the API address must be chosen when the server starts.
 */
export function proxy(request: NextRequest) {
  const api = process.env.ABP_API_URL ?? "http://127.0.0.1:8410";
  const path = request.nextUrl.pathname.slice("/api".length);
  return NextResponse.rewrite(new URL(path + request.nextUrl.search, api));
}

export const config = { matcher: "/api/:path+" };
