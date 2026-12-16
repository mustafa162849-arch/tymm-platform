import { describe, expect, it } from "vitest";
import { href, parse } from "./router";

describe("router", () => {
  it("bilinmeyen yolu Bugün'e düşürür", () => {
    expect(parse("")).toEqual({ name: "bugun" });
    expect(parse("#/yok")).toEqual({ name: "bugun" });
  });
  it("feynman düğümünü sorgudan okur ve geri yazar", () => {
    const r = parse("#/feynman?dugum=frac_add_diff");
    expect(r).toEqual({ name: "feynman", node: "frac_add_diff" });
    expect(parse(href(r))).toEqual(r);
  });
  it("e-posta ve sıfırlama bağlantılarının jetonunu okur", () => {
    expect(parse("#/sifre-sifirla?t=ab.cd")).toEqual({ name: "sifre-sifirla", token: "ab.cd" });
    expect(parse("#/eposta-dogrula")).toEqual({ name: "eposta-dogrula", token: "" });
  });
  it("düğüm adını kaçışlar", () => {
    expect(href({ name: "feynman", node: "a&b" })).toBe("#/feynman?dugum=a%26b");
  });
});
