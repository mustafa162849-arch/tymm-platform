import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Explanation } from "./api";
import { QuestionMeta, SolutionPanel } from "./Solution";

const cozum: Explanation = {
  dogru_index: 1, dogru_metin: "18", zorluk: "orta",
  cozumler: [
    { strateji: "cebirsel", ad: "Standart yol", adimlar: [
      { metin: "Önce çarpma işlemini yap", once: "2 + 5 × 4 - 4", sonra: "2 + 20 - 4", baglam: false },
      { metin: "Topla ve çıkar", once: "2 + 20 - 4", sonra: "18", baglam: false }] },
    { strateji: "sayi_dogrusu", ad: "Sayı doğrusu", adimlar: [
      { metin: "20 adım ileri git", once: "2 + 5 × 4 - 4", sonra: "22 - 4", baglam: false }] }],
  siklar: [
    { metin: "24", dogru: false, secilen: true, neden: "Çarpma önceliğini yok sayar. Bu hata 24 sonucunu verir.", yanilgi: "M_A" },
    { metin: "18", dogru: true, secilen: false, neden: "Doğru cevap.", yanilgi: null },
    { metin: "0", dogru: false, secilen: false, neden: "Hepsini toplar. Bu hata 0 sonucunu verir.", yanilgi: "M_B" },
    { metin: "2", dogru: false, secilen: false, neden: "Parantez hatası. Bu hata 2 sonucunu verir.", yanilgi: "M_C" }],
  video: { node_id: "n", title: "Video çözüm", beats: [{ narration: "Soru" }, { narration: "Doğru cevap 18." }] },
};

describe("çözüm paneli", () => {
  it("doğru cevabı, seçilen şıkkın nedenini ve iki çözüm yolunu gösterir", () => {
    render(<SolutionPanel cozum={cozum} chosen={0} />);
    expect(screen.getByText("Doğru cevap: 18")).toBeTruthy();
    expect(screen.getByText(/Senin seçimin \(24\): Çarpma önceliğini/)).toBeTruthy();
    expect(screen.getByText("Önce çarpma işlemini yap")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "2. yol: Sayı doğrusu" }));
    expect(screen.getByText("20 adım ileri git")).toBeTruthy();
    expect(screen.getByText("Neden diğer şıklar yanlış?")).toBeTruthy();
  });
  it("video çözümü istenince oynatıcı açılır, soru çöz bağlantısı gösterilmez", () => {
    render(<SolutionPanel cozum={cozum} chosen={1} />);
    expect(screen.queryByText(/Senin seçimin/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "🎬 Video çözümü izle" }));
    expect(screen.getByTestId("anlatim").textContent).toBe("Soru");
    expect(screen.queryByRole("link", { name: "Şimdi soru çöz" })).toBeNull();
  });
  it("zorluk ve yeni nesil rozetleri", () => {
    render(<QuestionMeta q={{ item_id: "i", stem: "s", options: [], zorluk: "ileri", yeni_nesil: true }} />);
    expect(screen.getByText("Yeni nesil")).toBeTruthy();
    expect(screen.getByText(/Gereksiz veri içerir/)).toBeTruthy();
  });
});
