import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "./api";

function mockFetch(body: unknown, init: { ok?: boolean; statusText?: string } = {}) {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: init.ok ?? true,
    statusText: init.statusText ?? "OK",
    json: async () => body,
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("api client", () => {
  it("posts credentials as JSON to the login endpoint", async () => {
    const fetchMock = mockFetch({ access_token: "abc" });

    const result = await api.auth.login("ada@example.com", "pw");

    expect(result).toEqual({ access_token: "abc" });
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/auth/login");
    expect(options.method).toBe("POST");
    expect(JSON.parse(options.body)).toEqual({ email: "ada@example.com", password: "pw" });
    expect(options.headers["Content-Type"]).toBe("application/json");
  });

  it("sends no Authorization header when there is no browser session", async () => {
    const fetchMock = mockFetch([]);

    await api.courses.list();

    expect(fetchMock.mock.calls[0][1].headers).not.toHaveProperty("Authorization");
  });

  it("attaches the stored bearer token in the browser", async () => {
    vi.stubGlobal("window", {});
    vi.stubGlobal("localStorage", { getItem: () => "tok-1" });
    const fetchMock = mockFetch([]);

    await api.orders.list();

    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer tok-1");
  });

  it("builds the product query string from its parameters", async () => {
    const fetchMock = mockFetch({ products: [], total: 0 });

    await api.products.list({ collection: "kits" });

    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/products?collection=kits");
  });

  it("raises the server's detail message on a failed request", async () => {
    mockFetch({ detail: "Already enrolled" }, { ok: false });

    await expect(api.courses.enroll("cloud-basics")).rejects.toThrow("Already enrolled");
  });

  it("falls back to the status text when the error body is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        statusText: "Bad Gateway",
        json: async () => {
          throw new Error("not json");
        },
      }),
    );

    await expect(api.products.get("x")).rejects.toThrow("Bad Gateway");
  });
});
