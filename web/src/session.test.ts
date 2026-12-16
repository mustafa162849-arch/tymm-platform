import { beforeEach, describe, expect, it } from "vitest";
import { clearSession, loadSession, saveSession } from "./session";

const acc = { id: "a", rol: "ogrenci" as const, ad: "Ada", sinif: 6, aktif: true };
beforeEach(() => localStorage.clear());

describe("session", () => {
  it("kaydedilen oturumu geri okur", () => {
    saveSession({ token: "t", account: acc });
    expect(loadSession()).toEqual({ token: "t", account: acc });
  });
  it("bozuk JSON'u temizler ve null döner", () => {
    localStorage.setItem("tymm.session.v2", "{bozuk");
    expect(loadSession()).toBeNull();
    expect(localStorage.getItem("tymm.session.v2")).toBeNull();
  });
  it("bilinmeyen rolü ve eksik alanı reddeder", () => {
    localStorage.setItem("tymm.session.v2", JSON.stringify({ token: "t", account: { ...acc, rol: "yonetici" } }));
    expect(loadSession()).toBeNull();
    localStorage.setItem("tymm.session.v2", JSON.stringify({ token: "t" }));
    expect(loadSession()).toBeNull();
  });
  it("clearSession siler", () => {
    saveSession({ token: "t", account: acc });
    clearSession();
    expect(loadSession()).toBeNull();
  });
});
