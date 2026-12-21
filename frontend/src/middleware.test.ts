import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { config, middleware } from "./middleware";

function request(path: string, cookie?: string) {
  return new NextRequest(`http://localhost:3000${path}`, {
    headers: cookie ? { cookie } : undefined,
  });
}

describe("route protection middleware", () => {
  it("redirects an anonymous dashboard visit to login, remembering the target", () => {
    const response = middleware(request("/dashboard/billing"));

    expect(response.status).toBe(307);
    const location = new URL(response.headers.get("location")!);
    expect(location.pathname).toBe("/login");
    expect(location.searchParams.get("redirect")).toBe("/dashboard/billing");
  });

  it("lets a visit with a session cookie through", () => {
    const response = middleware(request("/dashboard", "token=abc"));

    expect(response.headers.get("location")).toBeNull();
    expect(response.headers.get("x-middleware-next")).toBe("1");
  });

  it("does not gate public pages", () => {
    const response = middleware(request("/pricing"));

    expect(response.headers.get("location")).toBeNull();
  });

  it("is only registered for dashboard routes", () => {
    expect(config.matcher).toEqual(["/dashboard/:path*"]);
  });
});
