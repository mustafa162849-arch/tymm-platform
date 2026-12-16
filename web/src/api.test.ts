import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, request, setToken, setUnauthorizedHandler } from "./api";

const reply = (status: number, body: unknown) =>
  vi.spyOn(globalThis, "fetch").mockImplementation(() =>
    Promise.resolve(new Response(body === null ? "" : JSON.stringify(body), { status })));

afterEach(() => {
  vi.useRealTimers();
  setToken(null);
  setUnauthorizedHandler(null);
});

describe("request", () => {
  it("başarılı yanıtı döndürür", async () => {
    reply(200, { ok: 1 });
    await expect(request("GET", "/x")).resolves.toEqual({ ok: 1 });
  });
  it("sunucu detail metnini ApiError'a taşır", async () => {
    reply(403, { detail: "veli onayı bekleniyor" });
    await expect(request("GET", "/x")).rejects.toMatchObject({ status: 403, message: "veli onayı bekleniyor" });
  });
  it("doğrulama dizisini ham göstermez", async () => {
    reply(422, { detail: [{ loc: ["body"], msg: "x" }] });
    await expect(request("POST", "/x", {})).rejects.toMatchObject({ message: "Gönderilen bilgi geçersiz." });
  });
  it("gövdesiz hata yanıtında genel mesaj verir", async () => {
    reply(502, null);
    await expect(request("GET", "/x")).rejects.toMatchObject({ status: 502, message: "Beklenmeyen hata (502)." });
  });
  it("ağ hatasını Türkçe ApiError yapar", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("fail"));
    const e = await request("GET", "/x").catch((x: unknown) => x);
    expect(e).toBeInstanceOf(ApiError);
    expect((e as ApiError).status).toBe(0);
  });
  it("zaman aşımında istek iptal edilir", async () => {
    vi.useFakeTimers();
    vi.spyOn(globalThis, "fetch").mockImplementation((_u, init) => new Promise((_, rej) => {
      init?.signal?.addEventListener("abort", () => rej(new DOMException("a", "AbortError")));
    }));
    const p = request("GET", "/x").catch((x: unknown) => x);
    await vi.advanceTimersByTimeAsync(15_001);
    expect(((await p) as ApiError).message).toContain("yanıt vermedi");
  });
  it("POST gövdesini JSON gönderir", async () => {
    const f = reply(201, { id: "1" });
    await request("POST", "/x", { a: 1 });
    const init = f.mock.calls[0]?.[1];
    expect(init?.body).toBe('{"a":1}');
    expect((init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
  });
  it("jeton varsa Authorization başlığı eklenir, yoksa eklenmez", async () => {
    const f = reply(200, {});
    await request("GET", "/x");
    expect((f.mock.calls[0]?.[1]?.headers as Record<string, string>)["Authorization"]).toBeUndefined();
    setToken("abc");
    await request("GET", "/x");
    expect((f.mock.calls[1]?.[1]?.headers as Record<string, string>)["Authorization"]).toBe("Bearer abc");
  });
  it("oturumluyken 401 çıkış işleyicisini tetikler; giriş denemesindeki 401 tetiklemez", async () => {
    const out = vi.fn();
    setUnauthorizedHandler(out);
    setToken("abc");
    reply(401, { detail: "oturum geçersiz" });
    await expect(request("GET", "/x")).rejects.toMatchObject({ status: 401 });
    expect(out).toHaveBeenCalledTimes(1);
    await expect(request("POST", "/auth/login", {})).rejects.toBeInstanceOf(ApiError);
    expect(out).toHaveBeenCalledTimes(1);
  });
});
