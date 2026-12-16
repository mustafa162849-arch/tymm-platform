import { render, screen, fireEvent } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Player, beatDuration, pretty } from "./screens/Lesson";
import { href, parse } from "./router";

describe("ders oynatıcı", () => {
  it("denklemi okunur biçime çevirir", () => {
    expect(pretty("3*x+5=20")).toBe("3·x+5 = 20");
    expect(pretty("2^3")).toBe("2³");
    expect(pretty("25^(1/2)")).toBe("25^½");
  });
  it("sahne süresi metinle artar ve sınırlıdır", () => {
    expect(beatDuration({ narration: "a" })).toBeLessThan(beatDuration({ narration: "a".repeat(80) }));
    expect(beatDuration({ narration: "a".repeat(5000) })).toBe(14000);
  });
  it("ders yolu düğümü kaçışlar", () => {
    expect(parse(href({ name: "ders", node: "a&b" }))).toEqual({ name: "ders", node: "a&b" });
  });
  it("ileri/geri sahne değiştirir, denklem sonraki sahnelerde ekranda kalır", () => {
    const lesson = { node_id: "n", title: "T", ad: "N", sinif: 6, taslak: true, beats: [
      { narration: "bir" }, { narration: "iki", equation: "x+1=2" }, { narration: "üç" }] };
    render(<Player lesson={lesson} />);
    expect(screen.getByTestId("anlatim").textContent).toBe("bir");
    expect(screen.queryByTestId("denklem")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "İleri" }));
    fireEvent.click(screen.getByRole("button", { name: "İleri" }));
    expect(screen.getByTestId("anlatim").textContent).toBe("üç");
    expect(screen.getByTestId("denklem").textContent).toBe("x+1 = 2");
    expect(screen.getByRole("link", { name: "Şimdi soru çöz" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Geri" }));
    expect(screen.getByTestId("anlatim").textContent).toBe("iki");
  });
});
