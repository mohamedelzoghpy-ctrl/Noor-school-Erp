import { describe, expect, it, vi } from "vitest";

import {
  AUTH_EXPIRED_EVENT,
  ApiError,
  apiDownload,
  apiFetch,
  filenameFromDisposition,
  tokenStore,
} from "./client";

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

describe("api client", () => {
  it("shares a single refresh request between concurrent 401 responses", async () => {
    tokenStore.set("old-access", "old-refresh");
    let refreshCalls = 0;
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === "/api/v1/auth/refresh") {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        return jsonResponse({ access_token: "new-access", refresh_token: "new-refresh" });
      }
      const authorization = new Headers(init?.headers).get("Authorization");
      if (authorization === "Bearer new-access") {
        return jsonResponse({ ok: true, url });
      }
      return jsonResponse({ detail: "انتهت الجلسة" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    const [first, second] = await Promise.all([
      apiFetch<{ ok: boolean; url: string }>("/invoices"),
      apiFetch<{ ok: boolean; url: string }>("/students"),
    ]);

    expect(refreshCalls).toBe(1);
    expect(first.ok).toBe(true);
    expect(second.ok).toBe(true);
    expect(tokenStore.access).toBe("new-access");
    expect(tokenStore.refresh).toBe("new-refresh");
  });

  it("clears tokens and emits auth-expired when refresh is rejected", async () => {
    tokenStore.set("expired-access", "reused-refresh");
    const events: string[] = [];
    const listener = (event: Event) => events.push(event.type);
    window.addEventListener(AUTH_EXPIRED_EVENT, listener);
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      if (String(input) === "/api/v1/auth/refresh") {
        return jsonResponse({ detail: "invalid refresh token" }, 401);
      }
      return jsonResponse({ detail: "expired" }, 401);
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/auth/me")).rejects.toBeInstanceOf(ApiError);
    expect(tokenStore.access).toBeNull();
    expect(tokenStore.refresh).toBeNull();
    expect(events).toContain(AUTH_EXPIRED_EVENT);
    window.removeEventListener(AUTH_EXPIRED_EVENT, listener);
  });

  it("does not force a JSON content type for FormData uploads", async () => {
    tokenStore.set("access", "refresh");
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse({ created: 1 }, 201),
    );
    vi.stubGlobal("fetch", fetchMock);

    const form = new FormData();
    form.append("file", new Blob(["a,b"]), "students.csv");
    await apiFetch("/students/import", { method: "POST", body: form });

    const init = fetchMock.mock.calls[0]?.[1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(headers.get("Content-Type")).toBeNull();
    expect(headers.get("Authorization")).toBe("Bearer access");
  });

  it("surfaces string and validation error details", async () => {
    tokenStore.set("access", "refresh");
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(jsonResponse({ detail: "غير موجود" }, 404))
        .mockResolvedValueOnce(
          jsonResponse({ detail: [{ msg: "حقل مطلوب" }, { msg: "قيمة غير صالحة" }] }, 422),
        ),
    );

    await expect(apiFetch("/a")).rejects.toMatchObject({
      status: 404,
      message: "غير موجود",
    });
    await expect(apiFetch("/b")).rejects.toMatchObject({
      status: 422,
      message: "حقل مطلوب، قيمة غير صالحة",
    });
  });

  it("downloads with auth and uses the server filename", async () => {
    tokenStore.set("access", "refresh");
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) =>
      jsonResponse({ detail: "should not be json" }, 200, {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'attachment; filename="invoice-12.pdf"',
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    const name = await apiDownload("/invoices/12/pdf", "fallback.pdf");

    expect(name).toBe("invoice-12.pdf");
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    const headers = new Headers((fetchMock.mock.calls[0]?.[1] as RequestInit).headers);
    expect(headers.get("Authorization")).toBe("Bearer access");
    const anchor = clickSpy.mock.instances[0] as unknown as HTMLAnchorElement;
    expect(anchor.download).toBe("invoice-12.pdf");
  });

  it("falls back to the default download name and parses UTF-8 filenames", async () => {
    tokenStore.set("access", "refresh");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({}, 200, {
          "Content-Disposition": "attachment; filename*=UTF-8''%D8%AA%D9%82%D8%B1%D9%8A%D8%B1.xlsx",
        }),
      ),
    );
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => undefined);
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);

    await expect(apiDownload("/reports/fees/excel", "fees.xlsx")).resolves.toBe("تقرير.xlsx");
    expect(filenameFromDisposition('attachment; filename="a.pdf"')).toBe("a.pdf");
    expect(filenameFromDisposition("inline")).toBeNull();
  });
});
