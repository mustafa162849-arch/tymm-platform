"""Kavram rubrikleri: öğrenci anlatımında aranacak ana fikirler, önkoşul bağları, yanılgı izleri.

Desenler küçük harfe çevrilmiş Türkçe metinde aranır; sınırlı uzunlukta girdiyle çalışan basit, geri izleme
patlaması yapmayan ifadelerdir. ÖRNEK içerik: alan uzmanı onayı gerekir (seed.py ile aynı durum).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Idea:
    code: str
    label: str
    patterns: tuple[str, ...]
    weight: float
    question: str                      # eksikse sorulacak meraklı soru

    def matches(self, text: str) -> bool:
        return any(re.search(p, text) for p in self.patterns)


@dataclass(frozen=True)
class MisconceptionTrace:
    code: str                          # misconception.REGISTRY kodu
    patterns: tuple[str, ...]
    negations: tuple[str, ...]         # bu desenler varsa iz sayılmaz ("paydalar toplanmaz")
    question: str

    def found(self, text: str) -> bool:
        if any(re.search(n, text) for n in self.negations):
            return False
        return any(re.search(p, text) for p in self.patterns)


@dataclass(frozen=True)
class Rubric:
    node_id: str
    concept: str
    ideas: tuple[Idea, ...]
    prerequisite_links: tuple[Idea, ...]
    traces: tuple[MisconceptionTrace, ...] = field(default_factory=tuple)
    example_kind: str = "frac_add"     # 'frac_add' | 'linear_eq'


RUBRICS: dict[str, Rubric] = {
    "frac_add_diff": Rubric(
        "frac_add_diff", "Paydaları farklı kesirleri toplama",
        ideas=(
            Idea("ortak_payda", "Önce paydalar eşitlenir (ortak payda)",
                 (r"ortak payda", r"paydalar\w* eşitle", r"paydalar\w* (aynı|eşit) (yap|ol)", r"payda\w* eşitle"),
                 0.35, "Paydaları farklıyken neden hemen toplayamıyoruz?"),
            Idea("genisletme", "Pay ve payda aynı sayıyla çarpılarak genişletilir",
                 (r"genişlet", r"(pay ve payda|payı ve paydayı)\w* aynı sayı", r"aynı sayıyla çarp"),
                 0.25, "Kesrin payını ve paydasını aynı sayıyla çarpınca kesir değişir mi?"),
            Idea("paylar_toplanir", "Paydalar eşitlenince paylar toplanır",
                 (r"paylar\w* topla", r"payları toplarız", r"üstleri topla"),
                 0.2, "Paydalar eşit olunca hangi sayıları topluyoruz?"),
            Idea("payda_sabit", "Payda toplanmaz, aynı kalır",
                 (r"payda\w* (aynı|sabit) kal", r"payda\w* değişmez", r"payda\w* toplanmaz", r"paydayı toplamayız",
                  r"paydalar\w* toplamıyoruz"),
                 0.2, "Peki payları toplarken payda neden aynı kalıyor?"),
        ),
        prerequisite_links=(
            Idea("denk_kesir", "Denk kesirler", (r"denk kesir", r"değeri (değişmez|aynı kalır)"), 0.5,
                 "Genişletilmiş kesir ilk kesirle aynı büyüklükte mi, nasıl anlarız?"),
            Idea("ayni_paydali", "Aynı paydalı toplama", (r"paydaları aynı olan", r"aynı paydalı", r"eş parça"),
                 0.5, "Paydaları zaten aynı olan iki kesri nasıl toplardın?"),
        ),
        traces=(
            MisconceptionTrace(
                "M_FRAC_ADD_PARTS",
                (r"paylar\w* ve paydalar\w* (ayrı ayrı )?topla", r"paydalar\w* (da )?topla(r|rız|yın|dım|dık)?\b",
                 r"altları ve üstleri topla"),
                (r"paydalar\w* topla(n)?ma", r"paydalar\w* toplanmaz", r"paydayı toplamayız", r"paydalar\w* toplamıyoruz"),
                "1/2 ile 1/2'yi senin yönteminle toplasak 2/4 çıkıyor. Yarım ile yarım bir bütün etmez mi?"),
            MisconceptionTrace(
                "M_FRAC_ADD_MULTIPLY", (r"kesirleri çarp", r"payları çarp\w* paydaları çarp"),
                (r"çarpmayız", r"çarpma değil"),
                "Toplama yaparken çarpınca 1/2 + 1/2 = 1/4 olur; daha küçük bir sonuç mantıklı mı?"),
        ),
        example_kind="frac_add",
    ),
    "eq_two_step": Rubric(
        "eq_two_step", "İki adımlı birinci dereceden denklem",
        ideas=(
            Idea("iki_taraf", "Eşitliğin iki tarafına aynı işlem yapılır",
                 (r"(iki|her iki) taraf", r"eşitliğin (iki )?taraf", r"terazi", r"eşitlik bozulmaz"),
                 0.35, "Sadece bir tarafa işlem yapsaydık ne olurdu?"),
            Idea("ters_islem", "Ters işlemle bilinmeyen yalnız bırakılır",
                 (r"ters işlem", r"yalnız bırak", r"x'i yalnız", r"x yalnız"),
                 0.25, "Toplamayı geri almak için hangi işlemi yaparız?"),
            Idea("sira", "Önce sabit terim, sonra katsayı",
                 (r"önce\b.{0,60}\b(çıkar|topla)\w*.{0,80}\b(sonra|ardından)\b.{0,60}\bböl",),
                 0.25, "Önce katsayıya bölsek sabit terime ne olurdu?"),
            Idea("kontrol", "Bulunan değer yerine konup kontrol edilir",
                 (r"yerine koy", r"sağlama", r"kontrol et", r"doğrula"),
                 0.15, "Bulduğun x'in doğru olduğundan nasıl emin olursun?"),
        ),
        prerequisite_links=(
            Idea("tek_adim", "Tek adımlı denklem", (r"tek adım", r"x \+ ?\d+ ?= ?\d+"), 0.5,
                 "x + 3 = 10 gibi tek adımlı bir denklemi nasıl çözerdin?"),
            Idea("tam_sayi", "Tam sayılarla işlem", (r"negatif", r"eksi", r"işaret"), 0.5,
                 "Sabit terim karşı tarafa geçerken işaretine ne olur?"),
        ),
        traces=(
            MisconceptionTrace(
                "M_EQ_SIGN", (r"işaret\w* değiştirme(den|yiz)", r"aynı işaretle (geçir|taşı)"),
                (r"işaret\w* değişir",),
                "3'ü karşıya geçirirken işareti aynı kalsa denklem hâlâ sağlanır mı? Yerine koyup bakalım mı?"),
        ),
        example_kind="linear_eq",
    ),
}
