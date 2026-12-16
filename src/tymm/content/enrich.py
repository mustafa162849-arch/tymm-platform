"""Kavram zenginleştirmesi: gerçek ikinci çözüm stratejisi ve yeni nesil (işlevsel bağlamlı) soru kökü.

Rakip platformlar (Doping, Raunt, MEBİ) soruların çoğunu tek yol ve tek video ile çözer. Burada her kavram için
ana yoldan bağımsız ikinci bir strateji ve LGS tarzı, gereksiz veri içeren bağlamlı bir kök tanımlanır.
Her adım üretimde SymPy denklik denetiminden geçer; bağlamlı kökte `z` çözüm için gereksiz (çeldirici) veridir.
TASLAK: alan uzmanı onayı gerekir.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from math import gcd

from .engine import P, StepSpec, dec, fmt

F = Fraction


def n(p: P, k: str) -> int:
    return int(p[k])


def _lcm(a: int, b: int) -> int:
    return a * b // gcd(a, b)


AltOut = list[StepSpec] | tuple[str, list[StepSpec]]


@dataclass(frozen=True)
class Enrich:
    story: Callable[[P], str]                    # yeni nesil kök; p["z"] gereksiz veridir
    select: str                                  # modelleme adımı: hangi veri kullanılır, hangisi atılır
    alt_name: str | None = None                  # None: denklem türünde yerine koyarak kontrol stratejisi kullanılır
    alt: Callable[[P, Fraction], AltOut] | None = None      # (ad, adımlar) dönerse strateji adı ezilir


E: dict[str, Enrich] = {}


def _alt_sqrt(p: P, t: Fraction) -> list[StepSpec]:
    r = n(p, "r")
    s = next((d for d in range(2, r) if r % d == 0), None)
    if s is None:      # asal: kareler tablosu ile tanıma
        return [(f"Kareler tablosu: {r - 1}² = {(r - 1) ** 2}, {r}² = {r * r}", f"{r}^2", f"{r * r}", "temsil"),
                ("Tablodaki eşleşme karekökü verir", f"{r * r}^(1/2)", fmt(t), "muhakeme")]
    q = r // s
    return [(f"Sayıyı tam kare çarpanlarına ayır: {s * s} × {q * q}", f"{r * r}^(1/2)", f"{s}*({q * q})^(1/2)",
             "islem"),
            (f"√{s * s} = {s} ve √{q * q} = {q}", f"{s}*({q * q})^(1/2)", f"{s}*{q}", "islem"),
            ("Çarp", f"{s}*{q}", fmt(t), "islem")]


def _alt_exp(p: P, t: Fraction) -> list[StepSpec]:
    a, m = n(p, "a"), n(p, "m")
    if m == 2:          # dağılma özelliği: a² = a × (a − 1) + a
        return [(f"Dağılma özelliği: {a} × {a} = {a} × {a - 1} + {a}", f"{a}^2", f"{a}*{a - 1}+{a}", "temsil"),
                ("Çarpımı bul", f"{a}*{a - 1}+{a}", f"{a * (a - 1)}+{a}", "islem"),
                ("Topla", f"{a * (a - 1)}+{a}", fmt(t), "islem")]
    rest = "*".join([str(a)] * (m - 2))
    return [(f"İlk iki çarpanı çarp: {a} × {a} = {a * a}", f"{a}^{m}", f"{a * a}*{rest}", "islem"),
            ("Kalan çarpanlarla sırayla çarpmaya devam et", f"{a * a}*{rest}", fmt(t), "islem")]


def _alt_ratio(p: P, t: Fraction) -> list[StepSpec]:
    x, y = n(p, "a"), n(p, "b")
    out: list[StepSpec] = []
    while gcd(x, y) > 1:
        q = next(d for d in range(2, min(x, y) + 1) if x % d == 0 and y % d == 0)
        out.append((f"Pay ve paydayı {q} ile böl", f"{x}/{y}", f"{x // q}/{y // q}", "islem"))
        x, y = x // q, y // q
    out.append(("Ortak bölen kalmadı: en sade biçim", f"{x}/{y}", fmt(t), "muhakeme"))
    return out


def _alt_pyth(p: P, t: Fraction) -> list[StepSpec]:
    a, b = n(p, "a"), n(p, "b")
    g = gcd(a, b)
    a0, b0 = a // g, b // g
    c0 = n(p, "c") // g
    return [(f"Ortak çarpan {g}: kenarlar {a0} ve {b0} temel üçlüsünün {g} katı",
             f"({a * a}+{b * b})^(1/2)", f"{g}*({a0 * a0}+{b0 * b0})^(1/2)", "muhakeme"),
            (f"Temel Pisagor üçlüsü: {a0}-{b0}-{c0}", f"{g}*({a0 * a0}+{b0 * b0})^(1/2)", f"{g}*{c0}", "temsil"),
            ("Katsayıyla çarp", f"{g}*{c0}", fmt(t), "islem")]


def _alt_disc(p: P, t: Fraction) -> list[StepSpec]:
    m, pp, q = n(p, "m"), n(p, "p"), n(p, "q")
    p1 = m * (100 - pp)
    return [(f"İlk indirim tutarı {m * pp} TL; yeni fiyat {m * 100} − {m * pp} = {p1} TL",
             f"{m * 100}*(100-{pp})*(100-{q})/10000", f"{p1}*(100-{q})/100", "islem"),
            ("İkinci indirim tutarını yeni fiyat üzerinden bul ve çıkar", f"{p1}*(100-{q})/100",
             f"{p1}-{p1}*{q}/100", "islem"),
            ("Hesapla", f"{p1}-{p1}*{q}/100", fmt(t), "islem")]


def _alt_work(p: P, t: Fraction) -> list[StepSpec]:
    a, b = n(p, "a"), n(p, "b")
    lc = _lcm(a, b)
    return [(f"Toplam işi EKOK({a}, {b}) = {lc} birim kabul et; Ali günde {lc // a}, Veli günde {lc // b} birim yapar",
             f"1/(1/{a}+1/{b})", f"{lc}/({lc // a}+{lc // b})", "temsil"),
            ("Birlikte günlük iş miktarını topla", f"{lc}/({lc // a}+{lc // b})", f"{lc}/{lc // a + lc // b}", "islem"),
            ("Toplam işi günlük işe böl", f"{lc}/{lc // a + lc // b}", fmt(t), "islem")]


def _alt_avg(p: P, t: Fraction) -> list[StepSpec]:
    vs = [n(p, k) for k in "abcd"]
    m = min(vs)
    devs = "+".join(str(v - m) for v in vs)
    s = sum(v - m for v in vs)
    return [(f"En küçük değeri ({m}) taban al; diğerlerinin ondan farklarını yaz",
             f"({'+'.join(map(str, vs))})/4", f"{m}+({devs})/4", "temsil"),
            ("Farkları eşit paylaştır", f"{m}+({devs})/4", f"{m}+{s}/4", "islem"),
            ("Tabana ekle", f"{m}+{s}/4", fmt(t), "islem")]


def _alt_frac_mul(p: P, t: Fraction) -> list[StepSpec]:
    a, b, c, d = (n(p, k) for k in "abcd")
    g1, g2 = gcd(a, d), gcd(c, b)
    a1, d1, c1, b1 = a // g1, d // g1, c // g2, b // g2
    return [("Çarpmadan önce çapraz sadeleştir", f"({a}/{b})*({c}/{d})", f"({a1}/{b1})*({c1}/{d1})", "islem"),
            ("Küçülen sayılarla çarp", f"({a1}/{b1})*({c1}/{d1})", f"{a1 * c1}/{b1 * d1}", "islem"),
            ("Gerekirse sadeleştir", f"{a1 * c1}/{b1 * d1}", fmt(t), "islem")]


def _alt_rat(p: P, t: Fraction) -> AltOut:
    a, b, c, d = (n(p, k) for k in "abcd")
    lc = _lcm(b, d)
    if lc == b * d:     # EKOK = çarpım: ana yolla aynı olurdu; çapraz çarpım kuralı kullanılır
        return "capraz_carpim", [("Çapraz çarpım kuralı: (a·d − c·b) / (b·d)", f"{a}/{b}-{c}/{d}", f"({a}*{d}-{c}*{b})/({b}*{d})",
                 "islem"),
                ("Çarpımları hesapla", f"({a}*{d}-{c}*{b})/({b}*{d})", f"({a * d}-{c * b})/{b * d}", "islem"),
                ("Çıkar ve sadeleştir", f"({a * d}-{c * b})/{b * d}", fmt(t), "islem")]
    x, y = a * (lc // b), c * (lc // d)
    return [(f"Paydaları EKOK({b}, {d}) = {lc} ile eşitle", f"{a}/{b}-{c}/{d}", f"{x}/{lc}-{y}/{lc}", "islem"),
            ("Payları çıkar", f"{x}/{lc}-{y}/{lc}", f"{x - y}/{lc}", "islem"),
            ("Sadeleştir", f"{x - y}/{lc}", fmt(t), "islem")]


def _alt_dec_add(p: P, t: Fraction) -> list[StepSpec]:
    a, s = n(p, "A"), n(p, "t")
    w1, f1, w2, f2 = a // 100, a % 100, s // 10, (s % 10) * 10
    return [("Tam kısımları ve ondalık kısımları ayır", f"{a}/100+{s}/10", f"{w1}+{w2}+{f1}/100+{f2}/100", "temsil"),
            ("Tamları tamlarla, ondalıkları ondalıklarla topla", f"{w1}+{w2}+{f1}/100+{f2}/100",
             f"{w1 + w2}+{f1 + f2}/100", "islem"),
            ("Birleştir", f"{w1 + w2}+{f1 + f2}/100", fmt(t), "islem")]


def _alt_area_rect(p: P, t: Fraction) -> list[StepSpec]:
    a, b = n(p, "a"), n(p, "b")
    h1, h2 = b // 2, b - b // 2
    return [(f"Dikdörtgeni {a}×{h1} ve {a}×{h2} olmak üzere iki parçaya ayır", f"{a}*{b}", f"{a}*{h1}+{a}*{h2}",
             "temsil"),
            ("Parçaların alanlarını bul", f"{a}*{h1}+{a}*{h2}", f"{a * h1}+{a * h2}", "islem"),
            ("Alanları topla", f"{a * h1}+{a * h2}", fmt(t), "islem")]


def _alt_exp_laws(p: P, t: Fraction) -> list[StepSpec]:
    a, m, k = n(p, "a"), n(p, "m"), n(p, "k")
    prod = "*".join([str(a)] * (m + k))
    return [(f"Her üslü sayıyı açık çarpım olarak yaz: {m} + {k} = {m + k} tane {a}",
             f"{a ** m}*{a ** k}", prod, "temsil"),
            ("Çarpımı hesapla", prod, fmt(t), "islem")]


def _alt_ineq(p: P, t: Fraction) -> list[StepSpec]:
    a, b, c, k = n(p, "a"), n(p, "b"), n(p, "c"), n(p, "k")
    return [(f"x = {k} dene: sonuç {c}'den küçük değil, sağlamaz", f"{a}*{k}+{b}", f"{a * k + b}", "muhakeme"),
            (f"x = {k - 1} dene: sonuç {c}'den küçük, sağlar", f"{a}*{k - 1}+{b}", f"{a * (k - 1) + b}", "muhakeme"),
            (f"Sağlayan en büyük doğal sayı {k} − 1", f"{k}-1", fmt(t), "muhakeme")]


def _e(node: str, story: Callable[[P], str], select: str, alt_name: str | None = None,
       alt: Callable[[P, Fraction], AltOut] | None = None) -> None:
    E[node] = Enrich(story, select, alt_name, alt)


# ───────────────────────────── 5. sınıf ─────────────────────────────
_e("nat_order_ops",
   lambda p: (f"Bir kırtasiyede {n(p,'z')} raf var. Ece cebinde {n(p,'a')} TL ile giriyor, tanesi {n(p,'c')} TL olan "
              f"{n(p,'b')} kalem için babası ona para veriyor; sonra {n(p,'d')} TL'lik silgi alıyor. Kalemleri henüz "
              "almadıysa Ece'nin cebinde kaç TL vardır?"),
   "Raf sayısı gereksiz; cep parası, kalemlerin tutarı ve silgi fiyatı kullanılır",
   "sayi_dogrusu",
   lambda p, t: [(f"Sayı doğrusunda {n(p,'a')}'dan başla, {n(p,'b')} × {n(p,'c')} = {n(p,'b')*n(p,'c')} adım ileri git",
                  f"{n(p,'a')}+{n(p,'b')}*{n(p,'c')}-{n(p,'d')}", f"{n(p,'a')+n(p,'b')*n(p,'c')}-{n(p,'d')}", "temsil"),
                 (f"{n(p,'d')} adım geri gel", f"{n(p,'a')+n(p,'b')*n(p,'c')}-{n(p,'d')}", fmt(t), "islem")])
_e("frac_simplify",
   lambda p: (f"{n(p,'z')} kişilik bir sınıfta yapılan ankette {n(p,'b')*n(p,'k')} oyun {n(p,'a')*n(p,'k')} tanesi "
              "satranç için çıktı. Satranç oylarının tüm oylara oranını gösteren kesrin en sade biçimi hangisidir?"),
   "Sınıf mevcudu gereksiz; satranç oyu pay, tüm oylar paydadır",
   "carpanlara_ayirma",
   lambda p, t: [("Pay ve paydayı çarpanlarına ayır", f"{n(p,'a')*n(p,'k')}/{n(p,'b')*n(p,'k')}",
                  f"({n(p,'a')}*{n(p,'k')})/({n(p,'b')}*{n(p,'k')})", "temsil"),
                 (f"Ortak çarpan {n(p,'k')}'yı sadeleştir", f"({n(p,'a')}*{n(p,'k')})/({n(p,'b')}*{n(p,'k')})",
                  fmt(t), "islem")])
_e("frac_of_number",
   lambda p: (f"Bir kütüphanede {n(p,'z')} okuma masası ve {n(p,'b')*n(p,'m')} kitap var. Kitapların "
              f"{n(p,'a')}/{n(p,'b')}'i romandır. Kütüphanede kaç roman vardır?"),
   "Masa sayısı gereksiz; kitap sayısı ve kesir kullanılır",
   "once_carp_sonra_bol",
   lambda p, t: [(f"Sayıyı önce pay ({n(p,'a')}) ile çarp", f"{n(p,'b')*n(p,'m')}*{n(p,'a')}/{n(p,'b')}",
                  f"{n(p,'b')*n(p,'m')*n(p,'a')}/{n(p,'b')}", "islem"),
                 (f"Sonra paydaya ({n(p,'b')}) böl", f"{n(p,'b')*n(p,'m')*n(p,'a')}/{n(p,'b')}", fmt(t), "islem")])
_e("decimal_add",
   lambda p: (f"Elif'in {n(p,'z')} gün önce diktiği fidan {dec(p['A']/100)} m boyundadır. Bu hafta fidan "
              f"{dec(p['t']/10)} m daha uzarsa boyu kaç metre olur?"),
   "Gün sayısı gereksiz; mevcut boy ve uzama miktarı toplanır",
   "basamak_ayristirma", _alt_dec_add)
_e("perimeter_rect",
   lambda p: (f"Kenarları {n(p,'a')} m ve {n(p,'b')} m olan dikdörtgen bir bahçede {n(p,'z')} ağaç var. Bahçenin "
              "etrafı bir kez çitle çevrilecek. Kaç metre çit gerekir?"),
   "Ağaç sayısı gereksiz; çit çevre uzunluğudur",
   "kenar_kenar_toplama",
   lambda p, t: [("Dört kenarı tek tek yaz", f"2*({n(p,'a')}+{n(p,'b')})",
                  f"{n(p,'a')}+{n(p,'b')}+{n(p,'a')}+{n(p,'b')}", "temsil"),
                 ("Hepsini topla", f"{n(p,'a')}+{n(p,'b')}+{n(p,'a')}+{n(p,'b')}", fmt(t), "islem")])
_e("area_rect",
   lambda p: (f"{n(p,'z')} kişilik bir aile, kenarları {n(p,'a')} m ve {n(p,'b')} m olan dikdörtgen salonun zeminini "
              "1 m²'lik karolarla tamamen kaplayacak. Kaç karo gerekir?"),
   "Kişi sayısı gereksiz; karo sayısı zeminin alanıdır",
   "parcalama", _alt_area_rect)

# ───────────────────────────── 6. sınıf ─────────────────────────────
_e("int_ops",
   lambda p: (f"Bir dalgıç {n(p,'z')} dakikalık dalışında {n(p,'b')} kez {n(p,'a')} m aşağı iniyor, sonra "
              f"{n(p,'c')} m yukarı çıkıyor. Deniz seviyesini 0 alırsak dalgıcın son konumu kaç metredir?"),
   "Dalış süresi gereksiz; iniş negatif, çıkış pozitif alınır",
   "degisme_ozelligi",
   lambda p, t: [("Toplamanın yerini değiştir: önce çıkışı yaz", f"(-{n(p,'a')})*{n(p,'b')}+{n(p,'c')}",
                  f"{n(p,'c')}-{n(p,'a')*n(p,'b')}", "islem"),
                 ("Çıkarmayı yap", f"{n(p,'c')}-{n(p,'a')*n(p,'b')}", fmt(t), "islem")])
_e("frac_equiv",
   lambda p: (f"Bir tarif {n(p,'z')} kişilik ve {n(p,'b')} bardak undan {n(p,'a')} bardağı tam buğdaydır. Aynı oranla "
              f"{n(p,'b')*n(p,'k')} bardak un kullanılırsa kaç bardağı tam buğday olur?"),
   "Kişi sayısı gereksiz; un oranı korunur",
   "kat_bulma",
   lambda p, t: [(f"Payda {n(p,'b')}'den {n(p,'b')*n(p,'k')}'ye, yani {n(p,'k')} katına çıktı",
                  f"{n(p,'a')}/{n(p,'b')}=x/{n(p,'b')*n(p,'k')}", f"{n(p,'a')}/{n(p,'b')}=x/{n(p,'b')*n(p,'k')}",
                  "muhakeme"),
                 ("Payı da aynı katla çarp", f"{n(p,'a')}/{n(p,'b')}=x/{n(p,'b')*n(p,'k')}", f"x={fmt(t)}", "islem")])
_e("frac_same_den",
   lambda p: (f"Bir pizza {n(p,'d')} eş dilime bölünmüş. {n(p,'z')} arkadaştan Ali {n(p,'a')}/{n(p,'d')}'ini, Ayşe "
              f"{n(p,'b')}/{n(p,'d')}'ini yiyor. İkisi birlikte pizzanın ne kadarını yemiştir?"),
   "Arkadaş sayısı gereksiz; iki kişinin yediği kesirler toplanır",
   "gorsel_model",
   lambda p, t: [(f"Bütünü {n(p,'d')} eş parçaya böl; {n(p,'a')} ve {n(p,'b')} parçayı boya",
                  f"{n(p,'a')}/{n(p,'d')}+{n(p,'b')}/{n(p,'d')}", f"({n(p,'a')}+{n(p,'b')})/{n(p,'d')}", "temsil"),
                 ("Boyalı parçaları say", f"({n(p,'a')}+{n(p,'b')})/{n(p,'d')}", fmt(t), "islem")])
_e("frac_mul",
   lambda p: (f"Bir bahçenin {n(p,'a')}/{n(p,'b')}'ine sebze ekilmiştir. {n(p,'z')} sıra sebzenin "
              f"{n(p,'c')}/{n(p,'d')}'i domatestir. Domates bahçenin ne kadarını kaplar?"),
   "Sıra sayısı gereksiz; kesrin kesri çarpımla bulunur",
   "capraz_sadelestirme", _alt_frac_mul)
_e("frac_div",
   lambda p: (f"{n(p,'z')} öğrenci {n(p,'a')}/{n(p,'b')} litre meyve suyunu {n(p,'c')}/{n(p,'d')} litrelik "
              "bardaklara dolduruyor. Kaç bardak dolar?"),
   "Öğrenci sayısı gereksiz; toplam miktar bardak miktarına bölünür",
   "payda_esitleme",
   lambda p, t: [("Paydaları eşitle", f"({n(p,'a')}/{n(p,'b')})/({n(p,'c')}/{n(p,'d')})",
                  f"({n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'d')})/({n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')})", "islem"),
                 ("Paydalar eşitken payları böl",
                  f"({n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'d')})/({n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')})",
                  f"{n(p,'a')*n(p,'d')}/{n(p,'c')*n(p,'b')}", "islem"),
                 ("Sadeleştir", f"{n(p,'a')*n(p,'d')}/{n(p,'c')*n(p,'b')}", fmt(t), "islem")])
_e("decimal_mul",
   lambda p: (f"Kilogramı {dec(p['a']/10)} TL olan yemden {dec(p['b']/10)} kg alınıyor. Çiftlikte {n(p,'z')} tavuk "
              "vardır. Ödenecek tutar kaç TL'dir?"),
   "Tavuk sayısı gereksiz; birim fiyat ile miktar çarpılır",
   "kesir_carpimi",
   lambda p, t: [("Ondalık sayıları kesre çevir", f"{n(p,'a')}/10*{n(p,'b')}/10", f"({n(p,'a')}/10)*({n(p,'b')}/10)",
                  "temsil"),
                 ("Payları ve paydaları çarp", f"({n(p,'a')}/10)*({n(p,'b')}/10)", f"{n(p,'a')*n(p,'b')}/100", "islem"),
                 ("Ondalık gösterime çevir", f"{n(p,'a')*n(p,'b')}/100", fmt(t), "temsil")])
_e("ratio_simple",
   lambda p: (f"{n(p,'z')}. kattaki bir sınıfta {n(p,'a')} kız, {n(p,'b')} erkek öğrenci vardır. Kız öğrenci sayısının "
              "erkek öğrenci sayısına oranı en sade biçimde kaçtır?"),
   "Kat numarası gereksiz; oranın sırası kız : erkek",
   "asamali_sadelestirme", _alt_ratio)
_e("percent_of",
   lambda p: (f"{n(p,'z')} sınıflı bir okulda {n(p,'m')*20} öğrenci vardır. Öğrencilerin %{n(p,'p')}'i servisle "
              "geliyor. Servisle gelen öğrenci sayısı kaçtır?"),
   "Sınıf sayısı gereksiz; öğrenci sayısının yüzdesi bulunur",
   "kesir_kisayolu",
   lambda p, t: [(f"%{n(p,'p')} = {fmt(F(n(p,'p'), 100))} (sade kesir)", f"{n(p,'m')*20}*{n(p,'p')}/100",
                  f"{n(p,'m')*20}*{fmt(F(n(p,'p'), 100))}", "temsil"),
                 ("Sayının bu kesrini bul", f"{n(p,'m')*20}*{fmt(F(n(p,'p'), 100))}", fmt(t), "islem")])
_e("area_triangle",
   lambda p: (f"Üçgen biçimli bir yelkenin tabanı {n(p,'a')} dm, bu tabana ait yüksekliği {n(p,'h')} dm, yan kenarı "
              f"{n(p,'h')+n(p,'z')} dm'dir. Yelkenin alanı kaç dm²'dir?"),
   "Yan kenar gereksiz (yükseklik değildir); taban ve yükseklik kullanılır",
   "once_yarim",
   lambda p, t: [(f"Taban çift: önce yarısını al ({n(p,'a')} ÷ 2 = {n(p,'a')//2})", f"{n(p,'a')}*{n(p,'h')}/2",
                  f"{n(p,'a')//2}*{n(p,'h')}", "islem"),
                 ("Yükseklikle çarp", f"{n(p,'a')//2}*{n(p,'h')}", fmt(t), "islem")])
_e("avg",
   lambda p: (f"Bir öğrencinin 4 sınavdan aldığı puanlar {n(p,'a')}, {n(p,'b')}, {n(p,'c')} ve {n(p,'d')}'dir. "
              f"Sınavlar {n(p,'z')} hafta arayla yapılmıştır. Puanlarının aritmetik ortalaması kaçtır?"),
   "Hafta aralığı gereksiz; dört puan kullanılır",
   "taban_deger", _alt_avg)

# ───────────────────────────── 7. sınıf ─────────────────────────────
_e("rational_ops",
   lambda p: (f"{n(p,'z')} kişilik bir kulübün kartında {n(p,'a')}/{n(p,'b')} birim kredi vardı; "
              f"{n(p,'c')}/{n(p,'d')} birim harcandı. Kartta kalan kredi kaç birimdir? (Negatif sonuç borç demektir.)"),
   "Kişi sayısı gereksiz; ilk krediden harcanan çıkarılır",
   "ekok", _alt_rat)
_e("int_mul_div",
   lambda p: (f"Bir dondurucuda sıcaklık her saat {n(p,'a')} °C düşüyor. {n(p,'z')} raflı dondurucudaki değişim "
              f"(−{n(p,'a')}) × (−{n(p,'b')}) ÷ {n(p,'c')} işlemiyle modellenmiştir. İşlemin sonucu kaçtır?"),
   "Raf sayısı gereksiz; modeldeki işlem yapılır",
   "once_bol",
   lambda p, t: [(f"{n(p,'a')} sayısı {n(p,'c')}'ye tam bölünür; iki negatifin çarpımı pozitiftir",
                  f"(-{n(p,'a')})*(-{n(p,'b')})/{n(p,'c')}", f"{n(p,'a')//n(p,'c')}*{n(p,'b')}", "islem"),
                 ("Çarp", f"{n(p,'a')//n(p,'c')}*{n(p,'b')}", fmt(t), "islem")])
_e("exponent_eval",
   lambda p: (f"Bir bakteri her saatte {n(p,'a')} katına çıkıyor. Deney {n(p,'z')} kişilik bir ekiple yapılıyor. "
              f"1 bakteriyle başlanırsa {n(p,'m')} saat sonra kaç bakteri olur?"),
   "Ekip sayısı gereksiz; taban katlanma, üs saat sayısıdır",
   "ardisik_carpim", _alt_exp)
_e("percent_change",
   lambda p: (f"Bir mağazada {n(p,'z')} çeşit ürün vardır. {n(p,'m')*20} TL olan bir ürüne %{n(p,'p')} zam yapılıyor. "
              "Yeni fiyat kaç TL olur?"),
   "Çeşit sayısı gereksiz; eski fiyat ve zam oranı kullanılır",
   "once_zam_tutari",
   lambda p, t: [("Önce zam tutarını bul ve eski fiyata ekle", f"{n(p,'m')*20}*(100+{n(p,'p')})/100",
                  f"{n(p,'m')*20}+{n(p,'m')*20}*{n(p,'p')}/100", "islem"),
                 ("Zam tutarını hesapla", f"{n(p,'m')*20}+{n(p,'m')*20}*{n(p,'p')}/100",
                  f"{n(p,'m')*20}+{fmt(F(n(p,'m')*20*n(p,'p'), 100))}", "islem"),
                 ("Topla", f"{n(p,'m')*20}+{fmt(F(n(p,'m')*20*n(p,'p'), 100))}", fmt(t), "islem")])
_e("proportion_direct",
   lambda p: (f"{n(p,'z')} yaşındaki Can, {n(p,'a')} defter için {n(p,'a')*n(p,'u')} TL ödedi. Aynı fiyattan "
              f"{n(p,'c')} defter alırsa kaç TL öder?"),
   "Yaş gereksiz; defter sayısı ile fiyat doğru orantılıdır",
   "oranti_kurma",
   lambda p, t: [(f"Orantı kur: {n(p,'a')}/{n(p,'a')*n(p,'u')} = {n(p,'c')}/x, içler dışlar çarpımı",
                  f"{n(p,'a')}*x={n(p,'a')*n(p,'u')}*{n(p,'c')}", f"{n(p,'a')}*x={n(p,'a')*n(p,'u')*n(p,'c')}", "temsil"),
                 ("Katsayıya böl", f"{n(p,'a')}*x={n(p,'a')*n(p,'u')*n(p,'c')}", f"x={fmt(t)}", "islem")])
_e("proportion_inverse",
   lambda p: (f"{n(p,'a')} işçi, {n(p,'z')} katlı bir binanın boyasını {n(p,'b')} günde bitiriyor. Aynı verimle "
              f"{n(p,'c')} işçi aynı işi kaç günde bitirir?"),
   "Kat sayısı gereksiz; işçi × gün sabittir",
   "carpim_sabit",
   lambda p, t: [("Çarpım sabit: eski işçi × gün = yeni işçi × x", f"{n(p,'c')}*x={n(p,'a')}*{n(p,'b')}",
                  f"{n(p,'c')}*x={n(p,'a')*n(p,'b')}", "temsil"),
                 ("Katsayıya böl", f"{n(p,'c')}*x={n(p,'a')*n(p,'b')}", f"x={fmt(t)}", "islem")])
_e("eq_both_sides",
   lambda p: (f"İki kumbarada para var. Birincide {n(p,'b')} TL ve her hafta {n(p,'a')} TL, ikincide {n(p,'d')} TL ve "
              f"her hafta {n(p,'c')} TL birikiyor. Kumbaralar {n(p,'z')} cm yüksekliğindedir. Kaç hafta sonra "
              "kumbaralardaki para eşit olur?"),
   "Kumbara yüksekliği gereksiz; haftalık birikim ve başlangıç parası denklemi kurar",
   "once_sabitler",
   lambda p, t: [("Önce sabiti sağa geçir", f"{n(p,'a')}*x+{n(p,'b')}={n(p,'c')}*x+{n(p,'d')}",
                  f"{n(p,'a')}*x={n(p,'c')}*x+{n(p,'d')-n(p,'b')}", "islem"),
                 ("Bilinmeyenli terimleri sola topla", f"{n(p,'a')}*x={n(p,'c')}*x+{n(p,'d')-n(p,'b')}",
                  f"{n(p,'a')-n(p,'c')}*x={n(p,'d')-n(p,'b')}", "islem"),
                 ("Katsayıya böl", f"{n(p,'a')-n(p,'c')}*x={n(p,'d')-n(p,'b')}", f"x={n(p,'x')}", "islem")])
_e("subst_value",
   lambda p: (f"Bir sinema bileti x TL, mısır {n(p,'b')} TL'dir. {n(p,'a')} bilet alınıp {n(p,'c')} bilet iade ediliyor "
              f"ve bir mısır alınıyor. Salon {n(p,'z')}. sıradadır. x = {n(p,'k')} ise ödenen toplam "
              f"({n(p,'a')}x + {n(p,'b')} − {n(p,'c')}x) kaç TL'dir?"),
   "Sıra numarası gereksiz; ifadeye x değeri yazılır",
   "once_benzer_terimler",
   lambda p, t: [(f"Benzer terimleri birleştir: {n(p,'a')}x − {n(p,'c')}x = {n(p,'a')-n(p,'c')}x, sonra x yerine yaz",
                  f"{n(p,'a')}*{n(p,'k')}+{n(p,'b')}-{n(p,'c')}*{n(p,'k')}", f"{n(p,'a')-n(p,'c')}*{n(p,'k')}+{n(p,'b')}",
                  "islem"),
                 ("Hesapla", f"{n(p,'a')-n(p,'c')}*{n(p,'k')}+{n(p,'b')}", fmt(t), "islem")])
_e("circle_circ",
   lambda p: (f"Yarıçapı {n(p,'r')} m olan dairesel bir havuzun derinliği {n(p,'z')} m'dir. Havuzun kenarı bir kez "
              "şeritle çevrilecek. Kaç metre şerit gerekir? (π = 3 alınız.)"),
   "Derinlik gereksiz; şerit çemberin çevresidir",
   "cap_ile",
   lambda p, t: [(f"Çapı bul: 2 × {n(p,'r')} = {2*n(p,'r')}; Çevre = π × çap", f"2*3*{n(p,'r')}", f"3*{2*n(p,'r')}",
                  "temsil"),
                 ("Çarp", f"3*{2*n(p,'r')}", fmt(t), "islem")])
_e("circle_area",
   lambda p: (f"Yarıçapı {n(p,'r')} m olan dairesel bir çim alanın etrafında {n(p,'z')} bank vardır. Çim alanın "
              "alanı kaç m²'dir? (π = 3 alınız.)"),
   "Bank sayısı gereksiz; dairenin alanı bulunur",
   "farkli_gruplama",
   lambda p, t: [(f"Önce π × r = 3 × {n(p,'r')} = {3*n(p,'r')} bul", f"3*{n(p,'r')}*{n(p,'r')}",
                  f"{3*n(p,'r')}*{n(p,'r')}", "islem"),
                 ("r ile çarp", f"{3*n(p,'r')}*{n(p,'r')}", fmt(t), "islem")])
_e("angle_sum_triangle",
   lambda p: (f"Üçgen biçimli bir arsanın iki köşesindeki açılar {n(p,'a')}° ve {n(p,'b')}°'dir. Arsada {n(p,'z')} "
              "fidan vardır. Üçüncü köşedeki açı kaç derecedir?"),
   "Fidan sayısı gereksiz; iç açılar toplamı 180°",
   "sirali_cikarma",
   lambda p, t: [("Önce birinci açıyı 180°'den çıkar", f"180-{n(p,'a')}-{n(p,'b')}", f"{180-n(p,'a')}-{n(p,'b')}", "islem"),
                 ("Sonra ikinci açıyı çıkar", f"{180-n(p,'a')}-{n(p,'b')}", fmt(t), "islem")])
_e("pattern_nth",
   lambda p: (f"Bir merdivenin 1. basamağında {n(p,'a')} taş var ve her basamakta {n(p,'d')} taş artıyor. Merdiven "
              f"{n(p,'z')} m yüksekliğindedir. {n(p,'m')}. basamakta kaç taş vardır?"),
   "Yükseklik gereksiz; ilk terim ve ortak fark kullanılır",
   "genel_terim_formulu",
   lambda p, t: [(f"Genel terim: {n(p,'d')}·n + ({n(p,'a')} − {n(p,'d')}); n = {n(p,'m')} yaz",
                  f"{n(p,'a')}+({n(p,'m')}-1)*{n(p,'d')}", f"{n(p,'d')}*{n(p,'m')}+({n(p,'a')}-{n(p,'d')})", "temsil"),
                 ("Hesapla", f"{n(p,'d')}*{n(p,'m')}+({n(p,'a')}-{n(p,'d')})", fmt(t), "islem")])

# ───────────────────────────── 8. sınıf ─────────────────────────────
_e("sqrt_eval",
   lambda p: (f"Alanı {n(p,'r')*n(p,'r')} m² olan kare biçimli bir bahçede {n(p,'z')} gül vardır. Bahçenin bir "
              "kenarı kaç metredir?"),
   "Gül sayısı gereksiz; karenin kenarı alanın kareköküdür",
   "carpanlara_ayirma", _alt_sqrt)
_e("exp_laws",
   lambda p: (f"Bir dosya önce {n(p,'a')}^{n(p,'m')} parçaya, her parça da {n(p,'a')}^{n(p,'k')} parçaya bölünüyor. "
              f"İşlem {n(p,'z')} saniye sürüyor. Toplam kaç parça oluşur?"),
   "Süre gereksiz; aynı tabanlı üslü sayılar çarpılır",
   "acik_carpim", _alt_exp_laws)
_e("pythagoras",
   lambda p: (f"Bir duvara dayalı merdivenin alt ucu duvardan {n(p,'a')} dm uzakta, üst ucu yerden {n(p,'b')} dm "
              f"yüksektedir. Duvarın boyu {n(p,'b')+n(p,'z')} dm'dir. Merdivenin boyu kaç dm'dir?"),
   "Duvarın boyu gereksiz; dik kenarlar uzaklık ve yüksekliktir",
   "pisagor_uclusu", _alt_pyth)
_e("prob_simple",
   lambda p: (f"Bir torbada {n(p,'a')} kırmızı ve {n(p,'b')} mavi bilye, torbanın yanında {n(p,'z')} yeşil bilye "
              "vardır. Torbadan rastgele çekilen bir bilyenin kırmızı olma olasılığı kaçtır?"),
   "Torbanın dışındaki yeşil bilyeler gereksiz; yalnız torbadakiler sayılır",
   "tumleyen_olay",
   lambda p, t: [("Kırmızı olmama (mavi) olasılığını 1'den çıkar", f"{n(p,'a')}/({n(p,'a')}+{n(p,'b')})",
                  f"1-{n(p,'b')}/{n(p,'a')+n(p,'b')}", "muhakeme"),
                 ("Hesapla", f"1-{n(p,'b')}/{n(p,'a')+n(p,'b')}", fmt(t), "islem")])
_e("linear_slope",
   lambda p: (f"Bir rampanın başlangıcı A({n(p,'x1')}, {n(p,'y1')}), bitişi B({n(p,'x2')}, {n(p,'y2')}) noktasındadır. "
              f"Rampa {n(p,'z')} m genişliğindedir. Rampanın eğimi kaçtır?"),
   "Genişlik gereksiz; iki noktanın koordinatları kullanılır",
   "ters_sira_kontrol",
   lambda p, t: [("Noktaların sırasını değiştir: (y₁ − y₂) / (x₁ − x₂) aynı eğimi verir",
                  f"({n(p,'y2')}-{n(p,'y1')})/({n(p,'x2')}-{n(p,'x1')})",
                  f"({n(p,'y1')}-{n(p,'y2')})/({n(p,'x1')}-{n(p,'x2')})", "muhakeme"),
                 ("Farkları al", f"({n(p,'y1')}-{n(p,'y2')})/({n(p,'x1')}-{n(p,'x2')})",
                  f"{n(p,'y1')-n(p,'y2')}/{n(p,'x1')-n(p,'x2')}", "islem"),
                 ("Böl", f"{n(p,'y1')-n(p,'y2')}/{n(p,'x1')-n(p,'x2')}", fmt(t), "islem")])
_e("identity_eval",
   lambda p: (f"Kenarı {n(p,'a')} + {n(p,'b')} cm olan kare bir halının üzerinde {n(p,'z')} yastık vardır. "
              "Halının alanı kaç cm²'dir?"),
   "Yastık sayısı gereksiz; alan kenarın karesidir",
   "ozdeslik_acilimi",
   lambda p, t: [("Özdeşliği aç: a² + 2ab + b²", f"({n(p,'a')}+{n(p,'b')})^2",
                  f"{n(p,'a')}*{n(p,'a')}+2*{n(p,'a')}*{n(p,'b')}+{n(p,'b')}*{n(p,'b')}", "temsil"),
                 ("Terimleri hesapla", f"{n(p,'a')}*{n(p,'a')}+2*{n(p,'a')}*{n(p,'b')}+{n(p,'b')}*{n(p,'b')}",
                  f"{n(p,'a')**2}+{2*n(p,'a')*n(p,'b')}+{n(p,'b')**2}", "islem"),
                 ("Topla", f"{n(p,'a')**2}+{2*n(p,'a')*n(p,'b')}+{n(p,'b')**2}", fmt(t), "islem")])
_e("volume_prism",
   lambda p: (f"Boyutları {n(p,'a')} cm, {n(p,'b')} cm ve {n(p,'h')} cm olan kutu biçimli bir akvaryum "
              f"{n(p,'z')} balık için alınmıştır. Akvaryum tamamen dolarsa kaç cm³ su alır?"),
   "Balık sayısı gereksiz; su miktarı hacimdir",
   "farkli_taban",
   lambda p, t: [(f"Yan yüzü taban al: {n(p,'b')} × {n(p,'h')} = {n(p,'b')*n(p,'h')}",
                  f"{n(p,'a')}*{n(p,'b')}*{n(p,'h')}", f"{n(p,'a')}*{n(p,'b')*n(p,'h')}", "temsil"),
                 ("Kalan boyutla çarp", f"{n(p,'a')}*{n(p,'b')*n(p,'h')}", fmt(t), "islem")])
_e("inequality",
   lambda p: (f"Bir taksi açılışı {n(p,'b')} TL, km başına {n(p,'a')} TL alıyor. Elif'in {n(p,'c')} TL'den az ödemesi "
              f"gerekiyor ve yanında {n(p,'z')} arkadaşı var. Elif en çok kaç tam km gidebilir?"),
   "Arkadaş sayısı gereksiz; açılış + km ücreti üst sınırdan küçük olmalı",
   "deneme_kontrol", _alt_ineq)
_e("lgs_age",
   lambda p: (f"Bir annenin yaşı kızının yaşının {n(p,'k')} katıdır. Ailede {n(p,'z')} kedi vardır. Anne ile kızın "
              f"yaşları toplamı {(n(p,'k')+1)*n(p,'x')} ise kızın yaşı kaçtır?"),
   "Kedi sayısı gereksiz; kat ilişkisi ve toplam denklemi kurar",
   "parca_modeli",
   lambda p, t: [((f"Kızın yaşı 1 parça, annenin {n(p,'k')} parça: toplam {n(p,'k')+1} eş parça, "
                   f"{(n(p,'k')+1)*n(p,'x')} yaş"), f"{(n(p,'k')+1)*n(p,'x')}/({n(p,'k')}+1)",
                  f"{(n(p,'k')+1)*n(p,'x')}/{n(p,'k')+1}", "temsil"),
                 ("Bir parça = toplam ÷ parça sayısı; kızın yaşı bir parçadır",
                  f"{(n(p,'k')+1)*n(p,'x')}/{n(p,'k')+1}", fmt(t), "islem")])
_e("lgs_speed",
   lambda p: (f"Bir otobüs {n(p,'z')} mola yeri olan bir yolda önce saatte {n(p,'v1')} km hızla {n(p,'t1')} saat, "
              f"sonra saatte {n(p,'v2')} km hızla {n(p,'t2')} saat gidiyor. Otobüs toplam kaç km yol alır?"),
   "Mola yeri sayısı gereksiz; her etap için hız × zaman",
   "hiz_zaman_grafigi",
   lambda p, t: [("Hız-zaman grafiğinde yol, iki dikdörtgenin alanıdır: önce ikinci dikdörtgen",
                  f"{n(p,'v1')}*{n(p,'t1')}+{n(p,'v2')}*{n(p,'t2')}", f"{n(p,'v1')}*{n(p,'t1')}+{n(p,'v2')*n(p,'t2')}",
                  "temsil"),
                 ("Birinci dikdörtgenin alanını ekle", f"{n(p,'v1')}*{n(p,'t1')}+{n(p,'v2')*n(p,'t2')}", fmt(t), "islem")])
_e("lgs_discount2",
   lambda p: (f"Etiket fiyatı {n(p,'m')*100} TL olan bir ürüne önce %{n(p,'p')}, ardından yeni fiyat üzerinden "
              f"%{n(p,'q')} indirim yapılıyor. Mağaza {n(p,'z')} gün açıktır. Son fiyat kaç TL olur?"),
   "Gün sayısı gereksiz; indirimler ardışık uygulanır",
   "indirim_tutarlari", _alt_disc)
_e("lgs_work",
   lambda p: (f"Bir işi Ali tek başına {n(p,'a')} günde, Veli tek başına {n(p,'b')} günde bitirebiliyor. İş "
              f"{n(p,'z')} odalı bir evin boyasıdır. İkisi birlikte çalışırsa işi kaç günde bitirir?"),
   "Oda sayısı gereksiz; günlük iş oranları toplanır",
   "ekok_birim_is", _alt_work)
_e("lgs_share",
   lambda p: (f"{n(p,'u')*(n(p,'a')+n(p,'b'))} TL, Ece ile Mert'e {n(p,'a')}:{n(p,'b')} oranında paylaştırılıyor. "
              f"Ece {n(p,'z')}. sınıftadır. Ece kaç TL alır?"),
   "Sınıf bilgisi gereksiz; toplam ve oran kullanılır",
   "kesir_olarak_pay",
   lambda p, t: [(f"Ece'nin payı toplamın {n(p,'a')}/{n(p,'a')+n(p,'b')}'idir",
                  f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*{n(p,'a')}/({n(p,'a')}+{n(p,'b')})",
                  f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*({n(p,'a')}/{n(p,'a')+n(p,'b')})", "temsil"),
                 ("Toplamın bu kesrini bul", f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*({n(p,'a')}/{n(p,'a')+n(p,'b')})",
                  fmt(t), "islem")])
_e("eq_one_step",
   lambda p: (f"Bir kutuya {n(p,'z')} etiket yapıştırılmıştır. Kutudaki bilye sayısı x için "
              + [f"x + {n(p,'a')} = {n(p,'x')+n(p,'a')}", f"{n(p,'a')}x = {n(p,'a')*n(p,'x')}",
                 f"x − {n(p,'a')} = {n(p,'x')-n(p,'a')}"][n(p, 'f')] + " eşitliği veriliyor. Kutuda kaç bilye vardır?"),
   "Etiket sayısı gereksiz; verilen denklem çözülür")
