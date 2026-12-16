import { beforeEach, describe, expect, it } from "vitest";
import { clearProfile, loadProfile, saveProfile } from "./session";

beforeEach(() => localStorage.clear());

describe("session", () => {
  it("kaydedilen profili geri okur", () => {
    saveProfile({ id: "a", name: "Ada", grade: 6, active: true });
    expect(loadProfile()).toEqual({ id: "a", name: "Ada", grade: 6, active: true });
  });
  it("bozuk JSON'u temizler ve null döner", () => {
    localStorage.setItem("tymm.profile.v1", "{bozuk");
    expect(loadProfile()).toBeNull();
    expect(localStorage.getItem("tymm.profile.v1")).toBeNull();
  });
  it("eksik alanlı kaydı reddeder", () => {
    localStorage.setItem("tymm.profile.v1", JSON.stringify({ id: "a" }));
    expect(loadProfile()).toBeNull();
  });
  it("clearProfile siler", () => {
    saveProfile({ id: "a", name: "Ada", grade: 6, active: false });
    clearProfile();
    expect(loadProfile()).toBeNull();
  });
});
