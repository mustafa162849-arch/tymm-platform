import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, type Exam as ExamT, type ExamQuestion } from "./api";
import { href, parse } from "./router";
import { Exam, clock } from "./screens/Exam";

const q = (sira: number, extra: Partial<ExamQuestion> = {}): ExamQuestion => ({
  sira, item_id: `i${sira}`, stem: `Soru metni ${sira}`, options: ["1", "2", "3", "4"], dugum: "n", zorluk: "orta",
  yeni_nesil: false, secilen: null, isaretli: false, sure_ms: 0, ...extra,
});
const running = (over: Partial<ExamT> = {}): ExamT => ({
  id: "e1", tur: "lgs", baslik: "LGS Matematik Denemesi", durum: "devam", sure_ms: 2_400_000, kalan_ms: 2_400_000,
  baslangic: "2026-03-02T12:00:00Z", bitis_nedeni: null, cevaplanan: 0, sorular: [q(0), q(1), q(2)], ...over,
});

afterEach(() => vi.restoreAllMocks());

describe("deneme yardımcıları", () => {
  it("süreyi biçimler", () => {
    expect(clock(2_400_000)).toBe("40:00");
    expect(clock(61_001)).toBe("01:02");
    expect(clock(3_600_000 + 5000)).toBe("1:00:05");
    expect(clock(-5)).toBe("00:00");
  });
  it("sınav yolu kimliği taşır", () => {
    expect(parse(href({ name: "deneme", id: "a b" }))).toEqual({ name: "deneme", id: "a b" });
    expect(parse(href({ name: "deneme", id: null }))).toEqual({ name: "deneme", id: null });
  });
});

describe("kitapçık ekranı", () => {
  it("şık seçimi anında görünür ve kaydedilir; optik formda işaretlenir", async () => {
    vi.spyOn(api, "exam").mockResolvedValue(running());
    const save = vi.spyOn(api, "examAnswer").mockResolvedValue({ sira: 0, secilen: 1, isaretli: false, kalan_ms: 2_390_000, cevaplanan: 1 });
    render(<Exam lid="l" id="e1" nodes={[]} grade={8} />);
    expect(await screen.findByText("Soru metni 0")).toBeTruthy();
    expect(screen.getByRole("timer").textContent).toContain("40:00");
    fireEvent.click(within(screen.getByRole("group", { name: "Şıklar" })).getByRole("button", { name: "2" }));
    expect(screen.getByRole("button", { name: "Soru 1, cevap B" })).toBeTruthy();
    expect(save).toHaveBeenCalledWith("l", "e1", expect.objectContaining({ sira: 0, chosen_index: 1 }));
    await waitFor(() => expect(screen.getByText(/1\/3 cevaplandı/)).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Sonraki →" }));
    expect(screen.getByText("Soru metni 1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Sonra bakacağım/ }));
    expect(save).toHaveBeenLastCalledWith("l", "e1", expect.objectContaining({ sira: 1, chosen_index: null, isaretli: true }));
    expect(screen.getByRole("button", { name: "Soru 2, boş, işaretli" })).toBeTruthy();
  });

  it("kaydedilemeyen cevap geri alınır ve hata gösterilir", async () => {
    vi.spyOn(api, "exam").mockResolvedValue(running());
    vi.spyOn(api, "examAnswer").mockRejectedValue(new ApiError(0, "Bağlantı yok."));
    render(<Exam lid="l" id="e1" nodes={[]} grade={8} />);
    await screen.findByText("Soru metni 0");
    fireEvent.click(within(screen.getByRole("group", { name: "Şıklar" })).getByRole("button", { name: "3" }));
    await waitFor(() => expect(screen.getByText("Bağlantı yok.")).toBeTruthy());
    expect(screen.getByRole("button", { name: "Soru 1, boş" })).toBeTruthy();
  });

  it("teslim onay ister, boş soru sayısını söyler; süre dolunca sunucunun karnesi açılır", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "performance"] });
    try {
      const done: ExamT = running({
        durum: "tamamlandi", kalan_ms: null, bitis_nedeni: "sure",
        sorular: [q(0, { secilen: 0, dogru_index: 0, durum: "dogru" }), q(1, { durum: "bos", dogru_index: 2 }), q(2, { secilen: 1, dogru_index: 3, durum: "yanlis" })],
        sonuc: { soru: 3, dogru: 1, yanlis: 1, bos: 1, net: 0.67, basari: 0.22, ort_sure_ms: 1000, sure_ms: 2_400_000,
          konular: [{ dugum: "n", ad: "Karekök", soru: 3, dogru: 1, yanlis: 1, bos: 1, net: 0.67, basari: 0.22, ort_sure_ms: 1000 }],
          zorluk: {}, yanilgilar: [{ kod: "M", sayi: 1, metin: "Karekökü ikiye bölmek" }], zayif: ["n"],
          calisma_plani: [{ dugum: "n", ad: "Karekök", ustalik: 0.3, ders: true, once: [], sonraki_tekrar: null }] },
      });
      vi.spyOn(api, "exam").mockResolvedValueOnce(running({ kalan_ms: 2000 })).mockResolvedValue(done);
      const submit = vi.spyOn(api, "examSubmit").mockRejectedValue(new ApiError(409, "sınav tamamlandı"));
      render(<Exam lid="l" id="e1" nodes={[]} grade={8} />);
      await act(async () => { await Promise.resolve(); });
      await act(async () => { await Promise.resolve(); });
      fireEvent.click(screen.getAllByRole("button", { name: "Sınavı bitir" })[0]!);
      expect(screen.getByText(/3 boş soru var/)).toBeTruthy();
      await act(async () => { vi.advanceTimersByTime(3000); });
      vi.useRealTimers();
      await waitFor(() => expect(screen.getByText(/Süre doldu/)).toBeTruthy());
      expect(submit).toHaveBeenCalledTimes(1);
      expect(screen.getByText("0.67")).toBeTruthy();
      expect(screen.getByText(/Karekökü ikiye bölmek/)).toBeTruthy();
      expect(screen.getByRole("link", { name: "Dersi izle" })).toBeTruthy();
      expect(screen.getByRole("button", { name: /Yanlış ve boşlarımı tekrar çöz \(2\)/ })).toBeTruthy();
      expect(screen.getAllByRole("article")).toHaveLength(1);           // varsayılan süzgeç: yanlışlar
      fireEvent.click(screen.getByRole("tab", { name: /Tümü/ }));
      expect(screen.getAllByRole("article")).toHaveLength(3);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("başlangıç ekranı", () => {
  it("konu testi seçimi ve yarım kalan sınav", async () => {
    vi.spyOn(api, "exams").mockResolvedValue({
      acik: { id: "e9", tur: "konu", baslik: "Konu testi: Karekök", durum: "devam", soru_sayisi: 10, baslangic: "", bitis: null },
      gecmis: [{ id: "e0", tur: "lgs", baslik: "LGS Matematik Denemesi", durum: "tamamlandi", soru_sayisi: 20,
        baslangic: "2026-03-01T12:00:00Z", bitis: null, dogru: 12, yanlis: 3, bos: 5, net: 11 }],
      ucretsiz_kalan: null,
      bicimler: { lgs: { soru: 20, dakika: 40, sinif: 8 }, konu: { en_az: 5, en_cok: 20, konu_en_cok: 5, soru_basi_sn: 90 },
        net_kurali: "3 yanlış 1 doğruyu götürür" },
    });
    render(<Exam lid="l" id={null} grade={8} nodes={[
      { id: "sqrt_eval", ad: "Karekök", sinif: 8, feynman: false, ders: true, taslak: true },
      { id: "int_ops", ad: "Tam sayılar", sinif: 6, feynman: false, ders: true, taslak: true }]} />);
    expect(await screen.findByText(/Yarım kalan: Konu testi: Karekök/)).toBeTruthy();
    expect(screen.getByText(/en iyi net 11.00/)).toBeTruthy();
    expect((screen.getByRole("button", { name: "Denemeyi başlat" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByLabelText("Tam sayılar")).toBeNull();           // yalnız seçili sınıfın konuları
    fireEvent.click(screen.getByLabelText("Karekök"));
    expect(screen.getByRole("button", { name: "Testi başlat (1 konu)" })).toBeTruthy();
  });
});
