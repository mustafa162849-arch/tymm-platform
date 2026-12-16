"""TASLAK kavram kataloğu (5-8. sınıf ve LGS). Resmî TYMM metniyle doğrulanmamıştır.

Her kavram: parametre çekimi, ifade, soru kökü, çözüm adımları ve yanılgıya bağlı çeldirici kuralları.
Üretim ve doğrulama `engine.build_items` içindedir; burada yalnızca alan bilgisi vardır.
"""
from __future__ import annotations

import random
from fractions import Fraction
from math import gcd

from .engine import Concept, Mis, P, dec, fmt, register


def n(p: P, k: str) -> int:
    return int(p[k])


F = Fraction
CONCEPTS: list[Concept] = []


def add(c: Concept) -> None:
    register(c)
    CONCEPTS.append(c)


# ───────────────────────────── 5. sınıf ─────────────────────────────
def _draw_order(r: random.Random) -> dict[str, int] | None:
    a, b, c, d = r.randint(2, 20), r.randint(2, 9), r.randint(2, 9), r.randint(1, 15)
    return {"a": a, "b": b, "c": c, "d": d} if a + b * c - d > 0 else None


add(Concept(
    "nat_order_ops", "Doğal sayılarla işlem sırası", 5,
    "İşlemlerde önce çarpma ve bölme yapılır, sonra toplama ve çıkarma soldan sağa yapılır.",
    "Parantez yoksa çarpma her zaman toplamadan önce gelir.",
    _draw_order,
    lambda p: f"{n(p,'a')}+{n(p,'b')}*{n(p,'c')}-{n(p,'d')}",
    lambda p: f"{n(p,'a')} + {n(p,'b')} × {n(p,'c')} − {n(p,'d')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Önce çarpma işlemini yap", f"{n(p,'a')}+{n(p,'b')}*{n(p,'c')}-{n(p,'d')}",
         f"{n(p,'a')}+{n(p,'b')*n(p,'c')}-{n(p,'d')}", "islem"),
        ("Sonra soldan sağa topla ve çıkar", f"{n(p,'a')}+{n(p,'b')*n(p,'c')}-{n(p,'d')}", fmt(t), "islem")],
    (Mis("SOLDAN", "Çarpma önceliğini yok sayıp işlemleri soldan sağa yapar",
         lambda p: (p["a"] + p["b"]) * p["c"] - p["d"]),
     Mis("PARANTEZ", "Çıkarmayı çarpanın içine alır: b × (c − d)",
         lambda p: p["a"] + p["b"] * (p["c"] - p["d"])),
     Mis("HEPSI", "Tüm sayıları önce toplar sonra çarpar",
         lambda p: (p["a"] + p["b"]) * (p["c"] - p["d"]))),
))


def _draw_simplify(r: random.Random) -> dict[str, int] | None:
    a, b, k = r.randint(1, 8), r.randint(2, 9), r.randint(2, 9)
    return {"a": a, "b": b, "k": k} if gcd(a, b) == 1 and a < b else None


add(Concept(
    "frac_simplify", "Kesri sadeleştirme", 5,
    "Bir kesrin payını ve paydasını aynı sayıya bölmek kesrin değerini değiştirmez; bu işleme sadeleştirme denir.",
    "Pay ve paydayı aynı sayıya bölmelisin, birinden çıkarma yapma.",
    _draw_simplify,
    lambda p: f"{n(p,'a')*n(p,'k')}/{n(p,'b')*n(p,'k')}",
    lambda p: f"{n(p,'a')*n(p,'k')}/{n(p,'b')*n(p,'k')} kesrinin en sade biçimi aşağıdakilerden hangisidir?",
    lambda p, t: [
        (f"Pay ve paydayı ortak bölen {n(p,'k')} ile böl", f"{n(p,'a')*n(p,'k')}/{n(p,'b')*n(p,'k')}",
         f"{n(p,'a')}/{n(p,'b')}", "islem"),
        ("Pay ve paydanın başka ortak böleni kalmadı", f"{n(p,'a')}/{n(p,'b')}", fmt(t), "muhakeme")],
    (Mis("SADECE_PAY", "Yalnız payı böler, paydayı değiştirmez", lambda p: F(n(p, 'a'), n(p, 'b') * n(p, 'k'))),
     Mis("CIKARMA", "Pay ve paydadan aynı sayıyı çıkararak sadeleştirir",
         lambda p: F(n(p, 'a') * n(p, 'k') - n(p, 'k'), n(p, 'b') * n(p, 'k') - n(p, 'k'))),
     Mis("TERS", "Payı ve paydayı yer değiştirir", lambda p: F(n(p, 'b'), n(p, 'a'))),
     Mis("SADECE_PAYDA", "Yalnız paydayı böler", lambda p: F(n(p, 'a') * n(p, 'k'), n(p, 'b')))),
))


def _draw_frac_of(r: random.Random) -> dict[str, int] | None:
    b = r.randint(2, 9)
    a = r.randint(1, b - 1)
    return {"a": a, "b": b, "m": r.randint(2, 12)}


add(Concept(
    "frac_of_number", "Bir sayının kesri", 5,
    "Bir sayının a/b'sini bulmak için sayıyı b eş parçaya böler, a parçayı alırız.",
    "Önce paydaya böl, sonra paya çarp.",
    _draw_frac_of,
    lambda p: f"{n(p,'b')*n(p,'m')}*{n(p,'a')}/{n(p,'b')}",
    lambda p: f"{n(p,'b')*n(p,'m')} sayısının {n(p,'a')}/{n(p,'b')} kadarı kaçtır?",
    lambda p, t: [
        (f"Sayıyı {n(p,'b')} eş parçaya böl", f"{n(p,'b')*n(p,'m')}*{n(p,'a')}/{n(p,'b')}",
         f"{n(p,'m')}*{n(p,'a')}", "temsil"),
        (f"{n(p,'a')} parçayı al", f"{n(p,'m')}*{n(p,'a')}", fmt(t), "islem")],
    (Mis("SADECE_BOL", "Yalnız paydaya böler, payla çarpmayı unutur", lambda p: p["m"]),
     Mis("SADECE_CARP", "Yalnız payla çarpar, paydaya bölmeyi unutur", lambda p: p["b"] * p["m"] * p["a"]),
     Mis("TERS_KESIR", "Kesri ters çevirir: sayıyı b ile çarpıp a'ya böler",
         lambda p: p["b"] * p["m"] * p["b"] / p["a"]),
     Mis("TOPLA", "Çarpmak yerine toplar", lambda p: p["b"] * p["m"] + p["a"] / p["b"])),
))


def _draw_dec_add(r: random.Random) -> dict[str, int] | None:
    a, t = r.randint(105, 899), r.randint(11, 89)
    return {"A": a, "t": t} if a % 10 != 0 and t % 10 != 0 else None


add(Concept(
    "decimal_add", "Ondalık sayılarla toplama", 5,
    "Ondalık sayıları toplarken virgülleri alt alta getiririz; böylece onda birler onda birlerle, yüzde birler yüzde birlerle toplanır.",
    "Virgüller alt alta gelmeli; eksik basamağa sıfır yazabilirsin.",
    _draw_dec_add,
    lambda p: f"{n(p,'A')}/100+{n(p,'t')}/10",
    lambda p: f"{dec(p['A']/100)} + {dec(p['t']/10)} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("İkinci sayıyı yüzde birler basamağına tamamla (virgülleri alt alta getir)",
         f"{n(p,'A')}/100+{n(p,'t')}/10", f"{n(p,'A')}/100+{n(p,'t')*10}/100", "islem"),
        ("Sayıları topla", f"{n(p,'A')}/100+{n(p,'t')*10}/100", fmt(t), "islem")],
    (Mis("SAGA_HIZALA", "Sayıları sağa yaslayarak toplar (virgülleri hizalamaz)",
         lambda p: (p["A"] + p["t"]) / 100),
     Mis("VIRGUL_KAYDIR", "Virgülü bir basamak sola yazar", lambda p: (p["A"] + p["t"] * 10) / 1000),
     Mis("VIRGUL_SAG", "Virgülü bir basamak sağa yazar", lambda p: (p["A"] + p["t"] * 10) / 10)),
    show=dec,
))


def _draw_rect(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(2, 20), r.randint(2, 20)
    return {"a": a, "b": b} if a != b else None


add(Concept(
    "perimeter_rect", "Dikdörtgenin çevresi", 5,
    "Dikdörtgenin çevresi, tüm kenar uzunluklarının toplamıdır: iki kısa ile iki uzun kenar.",
    "Çevre uzunluktur (cm), alan ise yüzeydir (cm²). Karıştırma.",
    _draw_rect,
    lambda p: f"2*({n(p,'a')}+{n(p,'b')})",
    lambda p: f"Kenar uzunlukları {n(p,'a')} cm ve {n(p,'b')} cm olan dikdörtgenin çevresi kaç cm'dir?",
    lambda p, t: [
        ("Komşu iki kenarı topla", f"2*({n(p,'a')}+{n(p,'b')})", f"2*{n(p,'a')+n(p,'b')}", "islem"),
        ("Toplamı 2 ile çarp", f"2*{n(p,'a')+n(p,'b')}", fmt(t), "islem")],
    (Mis("ALAN", "Çevre yerine alanı hesaplar", lambda p: p["a"] * p["b"]),
     Mis("YARIM", "İki kenarı toplar, 2 ile çarpmayı unutur", lambda p: p["a"] + p["b"]),
     Mis("BIR_KISA", "Bir kısa, iki uzun kenarı toplar", lambda p: 2 * p["a"] + p["b"])),
))

add(Concept(
    "area_rect", "Dikdörtgenin alanı", 5,
    "Dikdörtgenin alanı, uzun kenar ile kısa kenarın çarpımıdır.",
    "Alan birimi karedir: cm², m².",
    _draw_rect,
    lambda p: f"{n(p,'a')}*{n(p,'b')}",
    lambda p: f"Kenar uzunlukları {n(p,'a')} cm ve {n(p,'b')} cm olan dikdörtgenin alanı kaç cm²'dir?",
    lambda p, t: [
        ("Alan = uzun kenar × kısa kenar", f"{n(p,'a')}*{n(p,'b')}", fmt(t), "islem"),
        ("Sonuç cm² cinsindendir", fmt(t), fmt(t), "temsil")],
    (Mis("CEVRE", "Alan yerine çevreyi hesaplar", lambda p: 2 * (p["a"] + p["b"])),
     Mis("TOPLAM", "Kenarları toplar", lambda p: p["a"] + p["b"]),
     Mis("YARI", "Alanı üçgen gibi ikiye böler", lambda p: p["a"] * p["b"] / 2)),
))

# ───────────────────────────── 6. sınıf ─────────────────────────────
add(Concept(
    "int_ops", "Tam sayılarla dört işlem", 6,
    "Aynı işaretli iki tam sayının çarpımı pozitif, farklı işaretlilerin çarpımı negatiftir.",
    "Önce çarpmanın işaretini belirle, sonra toplamayı yap.",
    lambda r: {"a": r.randint(2, 12), "b": r.randint(2, 9), "c": r.randint(1, 40)},
    lambda p: f"(-{n(p,'a')})*{n(p,'b')}+{n(p,'c')}",
    lambda p: f"(−{n(p,'a')}) × {n(p,'b')} + {n(p,'c')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Negatif ile pozitifin çarpımı negatiftir", f"(-{n(p,'a')})*{n(p,'b')}+{n(p,'c')}",
         f"-{n(p,'a')*n(p,'b')}+{n(p,'c')}", "islem"),
        ("Toplamı hesapla", f"-{n(p,'a')*n(p,'b')}+{n(p,'c')}", fmt(t), "islem")],
    (Mis("ISARET", "Çarpımın işaretini yok sayar", lambda p: p["a"] * p["b"] + p["c"]),
     Mis("HEPSI_NEG", "Toplamayı da negatif alır", lambda p: -(p["a"] * p["b"]) - p["c"]),
     Mis("PARANTEZ", "Toplamı çarpana katar: (−a) × (b + c)", lambda p: -p["a"] * (p["b"] + p["c"]))),
    max_abs=300,
))

def _draw_equiv(r: random.Random) -> dict[str, int] | None:
    a, b, k = r.randint(1, 8), r.randint(2, 9), r.randint(2, 9)
    return {"a": a, "b": b, "k": k} if a < b else None


add(Concept(
    "frac_equiv", "Denk kesirler", 6,
    "Pay ve paydayı aynı sayıyla çarparsak denk (eşit değerli) bir kesir elde ederiz.",
    "Çarpan paydaya nasıl uygulandıysa paya da aynen uygulanır.",
    _draw_equiv,
    lambda p: f"{n(p,'a')}/{n(p,'b')}=x/{n(p,'b')*n(p,'k')}",
    lambda p: f"{n(p,'a')}/{n(p,'b')} = □/{n(p,'b')*n(p,'k')} eşitliğinde □ yerine hangi sayı gelmelidir?",
    lambda p, t: [
        (f"İki tarafı {n(p,'b')*n(p,'k')} ile çarp", f"{n(p,'a')}/{n(p,'b')}=x/{n(p,'b')*n(p,'k')}",
         f"{n(p,'a')*n(p,'k')}=x", "islem"),
        ("Bilinmeyeni oku", f"{n(p,'a')*n(p,'k')}=x", f"x={fmt(t)}", "islem")],
    (Mis("TOPLA", "Paydaya eklenen sayıyı paya da ekler", lambda p: p["a"] + (p["b"] * p["k"] - p["b"])),
     Mis("PAYDA_KOPYA", "Paydayı payın yerine yazar", lambda p: p["b"] * p["k"]),
     Mis("DEGISMEZ", "Payı değiştirmez", lambda p: p["a"]),
     Mis("CARPAN_EKLE", "Çarpan yerine paya yalnız çarpanı ekler", lambda p: p["a"] + p["k"])),
    kind="equation",
))


def _draw_same_den(r: random.Random) -> dict[str, int] | None:
    d = r.randint(5, 12)
    a, b = r.randint(1, d - 2), r.randint(1, d - 2)
    return {"a": a, "b": b, "d": d} if a + b < d + 3 and gcd(a + b, d) == 1 else None


add(Concept(
    "frac_same_den", "Paydaları aynı kesirleri toplama", 6,
    "Paydaları aynı kesirleri toplarken paylar toplanır, payda aynen yazılır.",
    "Payda parça sayısını gösterir; parça boyu değişmediği için payda toplanmaz.",
    _draw_same_den,
    lambda p: f"{n(p,'a')}/{n(p,'d')}+{n(p,'b')}/{n(p,'d')}",
    lambda p: f"{n(p,'a')}/{n(p,'d')} + {n(p,'b')}/{n(p,'d')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Payları topla, paydayı aynen yaz", f"{n(p,'a')}/{n(p,'d')}+{n(p,'b')}/{n(p,'d')}",
         f"{n(p,'a')+n(p,'b')}/{n(p,'d')}", "islem"),
        ("Sonucu en sade biçimde yaz", f"{n(p,'a')+n(p,'b')}/{n(p,'d')}", fmt(t), "islem")],
    (Mis("PAYDA_TOPLA", "Paydaları da toplar", lambda p: F(n(p, 'a') + n(p, 'b'), 2 * n(p, 'd'))),
     Mis("PAY_CARP", "Payları çarpar", lambda p: F(n(p, 'a') * n(p, 'b'), n(p, 'd'))),
     Mis("PAYDA_CARP", "Paydaları çarpar", lambda p: F(n(p, 'a') + n(p, 'b'), n(p, 'd') * n(p, 'd'))),
     Mis("CIKAR", "Toplamak yerine çıkarır", lambda p: F(abs(n(p, 'a') - n(p, 'b')) + 1, n(p, 'd')))),
))


def _draw_mul(r: random.Random) -> dict[str, int] | None:
    b, d = r.randint(2, 9), r.randint(2, 9)
    a, c = r.randint(1, b), r.randint(1, d)
    return {"a": a, "b": b, "c": c, "d": d} if b != d and a * c != b * d else None


add(Concept(
    "frac_mul", "Kesirlerde çarpma", 6,
    "Kesirleri çarparken paylar kendi arasında, paydalar kendi arasında çarpılır.",
    "Çarpmada payda eşitlemeye gerek yoktur.",
    _draw_mul,
    lambda p: f"({n(p,'a')}/{n(p,'b')})*({n(p,'c')}/{n(p,'d')})",
    lambda p: f"{n(p,'a')}/{n(p,'b')} × {n(p,'c')}/{n(p,'d')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Payları ve paydaları ayrı ayrı çarp", f"({n(p,'a')}/{n(p,'b')})*({n(p,'c')}/{n(p,'d')})",
         f"{n(p,'a')*n(p,'c')}/{n(p,'b')*n(p,'d')}", "islem"),
        ("Sadeleştir", f"{n(p,'a')*n(p,'c')}/{n(p,'b')*n(p,'d')}", fmt(t), "islem")],
    (Mis("BOLME", "Çarpma yerine bölme yapar (ikinci kesri ters çevirir)",
         lambda p: F(n(p, 'a') * n(p, 'd'), n(p, 'b') * n(p, 'c'))),
     Mis("TOPLAMA", "Payları ve paydaları ayrı ayrı toplar", lambda p: F(n(p, 'a') + n(p, 'c'), n(p, 'b') + n(p, 'd'))),
     Mis("PAYDA_TOPLA", "Payları çarpar, paydaları toplar", lambda p: F(n(p, 'a') * n(p, 'c'), n(p, 'b') + n(p, 'd'))),
     Mis("PAYDA_SABIT", "Yalnız payları çarpar", lambda p: F(n(p, 'a') * n(p, 'c'), n(p, 'b')))),
))


def _draw_div(r: random.Random) -> dict[str, int] | None:
    b, d = r.randint(2, 9), r.randint(2, 9)
    a, c = r.randint(1, 9), r.randint(1, 9)
    return {"a": a, "b": b, "c": c, "d": d} if a * d != b * c and a * c != b * d and a != c else None


add(Concept(
    "frac_div", "Kesirlerde bölme", 7,
    "Bir kesri başka bir kesre bölmek, birinciyi ikincinin tersiyle çarpmaktır.",
    "Yalnızca bölen kesir ters çevrilir.",
    _draw_div,
    lambda p: f"({n(p,'a')}/{n(p,'b')})/({n(p,'c')}/{n(p,'d')})",
    lambda p: f"{n(p,'a')}/{n(p,'b')} ÷ {n(p,'c')}/{n(p,'d')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Bölen kesri ters çevirip çarp", f"({n(p,'a')}/{n(p,'b')})/({n(p,'c')}/{n(p,'d')})",
         f"({n(p,'a')}/{n(p,'b')})*({n(p,'d')}/{n(p,'c')})", "islem"),
        ("Payları ve paydaları çarp", f"({n(p,'a')}/{n(p,'b')})*({n(p,'d')}/{n(p,'c')})",
         f"{n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'c')}", "islem"),
        ("Sadeleştir", f"{n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'c')}", fmt(t), "islem")],
    (Mis("TERS_YOK", "Ters çevirmeden çarpar", lambda p: F(n(p, 'a') * n(p, 'c'), n(p, 'b') * n(p, 'd'))),
     Mis("ILK_TERS", "Yanlış kesri ters çevirir (bölüneni)", lambda p: F(n(p, 'b') * n(p, 'c'), n(p, 'a') * n(p, 'd'))),
     Mis("CIKAR", "Bölme yerine çıkarma yapar", lambda p: F(n(p, 'a'), n(p, 'b')) - F(n(p, 'c'), n(p, 'd'))),
     Mis("PAYDA_EKLE", "Ters çevirip paydaları toplar", lambda p: F(n(p, 'a') * n(p, 'd'), n(p, 'b') + n(p, 'c')))),
))


def _draw_dec_mul(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(2, 9), r.randint(2, 9)
    return {"a": a, "b": b}


add(Concept(
    "decimal_mul", "Ondalık sayılarla çarpma", 6,
    "Ondalık sayıları virgülsüzmüş gibi çarparız; sonuçta virgülden sonraki basamak sayısı iki çarpanınkinin toplamı kadar olur.",
    "0,3 × 0,4 işleminde virgülden sonra toplam 2 basamak vardır.",
    _draw_dec_mul,
    lambda p: f"{n(p,'a')}/10*{n(p,'b')}/10",
    lambda p: f"{dec(p['a']/10)} × {dec(p['b']/10)} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Virgülleri yok sayıp çarp", f"{n(p,'a')}/10*{n(p,'b')}/10", f"{n(p,'a')*n(p,'b')}/100", "islem"),
        ("Toplam iki basamak olacak şekilde virgülü yerleştir", f"{n(p,'a')*n(p,'b')}/100", fmt(t), "temsil")],
    (Mis("TEK_BASAMAK", "Virgülü yalnız bir basamak yerleştirir", lambda p: p["a"] * p["b"] / 10),
     Mis("VIRGULSUZ", "Virgülü hiç yerleştirmez", lambda p: p["a"] * p["b"]),
     Mis("UC_BASAMAK", "Virgülü üç basamak yerleştirir", lambda p: p["a"] * p["b"] / 1000),
     Mis("TOPLAMA", "Çarpmak yerine toplar", lambda p: (p["a"] + p["b"]) / 10)),
    show=dec, max_abs=100,
))

add(Concept(
    "eq_one_step", "Tek adımlı denklem", 7,
    "Denklemde bilinmeyeni yalnız bırakmak için yapılan işlemin tersini iki tarafa da uygularız.",
    "Toplamanın tersi çıkarma, çarpmanın tersi bölmedir.",
    lambda r: {"f": r.randint(0, 2), "a": r.randint(2, 12), "x": r.randint(2, 15)},
    lambda p: [f"x+{n(p,'a')}={n(p,'x')+n(p,'a')}", f"{n(p,'a')}*x={n(p,'a')*n(p,'x')}",
               f"x-{n(p,'a')}={n(p,'x')-n(p,'a')}"][n(p, 'f')],
    lambda p: [f"x + {n(p,'a')} = {n(p,'x')+n(p,'a')} denkleminde x kaçtır?",
               f"{n(p,'a')}x = {n(p,'a')*n(p,'x')} denkleminde x kaçtır?",
               f"x − {n(p,'a')} = {n(p,'x')-n(p,'a')} denkleminde x kaçtır?"][n(p, 'f')],
    lambda p, t: [
        (["Her iki taraftan sabiti çıkar", "Her iki tarafı katsayıya böl", "Her iki tarafa sabiti ekle"][n(p, 'f')],
         [f"x+{n(p,'a')}={n(p,'x')+n(p,'a')}", f"{n(p,'a')}*x={n(p,'a')*n(p,'x')}",
          f"x-{n(p,'a')}={n(p,'x')-n(p,'a')}"][n(p, 'f')], f"x={n(p,'x')}", "islem")],
    (Mis("AYNI_ISLEM", "Tersini değil aynı işlemi uygular",
         lambda p: [p["x"] + 2 * p["a"], p["a"] * p["a"] * p["x"], p["x"] - 2 * p["a"]][n(p, 'f')]),
     Mis("TERS_KONUM", "Sayıları yer değiştirerek işlem yapar",
         lambda p: [p["a"] - (p["x"] + p["a"]), F(p["a"], p["a"] * p["x"]), p["a"] - (p["x"] - p["a"])][n(p, 'f')]),
     Mis("SABIT_AL", "Denklemin sağ tarafını bilinmeyen sanır",
         lambda p: [p["x"] + p["a"], p["a"] * p["x"], p["x"] - p["a"]][n(p, 'f')])),
    kind="equation", max_abs=200,
))


def _draw_ratio(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(2, 30), r.randint(2, 30)
    return {"a": a, "b": b} if a != b and gcd(a, b) > 1 else None


add(Concept(
    "ratio_simple", "Oran ve sadeleştirme", 6,
    "İki çokluğun birbirine oranı, birinin diğerine bölünmesiyle bulunur ve en sade kesir biçiminde yazılır.",
    "Sırası önemli: 'a'nın b'ye oranı' a/b'dir.",
    _draw_ratio,
    lambda p: f"{n(p,'a')}/{n(p,'b')}",
    lambda p: (f"Bir sınıfta {n(p,'a')} kız, {n(p,'b')} erkek öğrenci vardır. Kız öğrenci sayısının erkek öğrenci "
               "sayısına oranı en sade biçimde kaçtır?"),
    lambda p, t: [
        ("Oranı kesir olarak yaz", f"{n(p,'a')}/{n(p,'b')}", f"{n(p,'a')}/{n(p,'b')}", "temsil"),
        ("Ortak bölenle sadeleştir", f"{n(p,'a')}/{n(p,'b')}", fmt(t), "islem")],
    (Mis("TERS", "Oranın sırasını ters yazar", lambda p: F(n(p, 'b'), n(p, 'a'))),
     Mis("PARCA_BUTUN", "Parçayı bütüne oranlar: a/(a+b)", lambda p: F(n(p, 'a'), n(p, 'a') + n(p, 'b'))),
     Mis("FARK", "Oran yerine farkı yazar", lambda p: abs(p["a"] - p["b"])),
     Mis("SADELESMEMIS_TERS", "Toplama oranlar: (a+b)/b", lambda p: F(n(p, 'a') + n(p, 'b'), n(p, 'b')))),
))

add(Concept(
    "percent_of", "Bir sayının yüzdesi", 6,
    "Yüzde p, yüzde p/100 demektir; bir sayının yüzdesini bulmak için sayıyı p ile çarpıp 100'e böleriz.",
    "%50 yarısı, %25 dörtte biridir; sonucu bu kısayollarla kontrol et.",
    lambda r: {"m": r.randint(2, 40), "p": r.choice([5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 80])},
    lambda p: f"{n(p,'m')*20}*{n(p,'p')}/100",
    lambda p: f"{n(p,'m')*20} sayısının %{n(p,'p')}'i kaçtır?",
    lambda p, t: [
        ("Yüzdeyi 100'e bölerek kesre çevir", f"{n(p,'m')*20}*{n(p,'p')}/100", f"{n(p,'m')*20}*{n(p,'p')}/100", "temsil"),
        ("Sayıyla çarp", f"{n(p,'m')*20}*{n(p,'p')}/100", fmt(t), "islem")],
    (Mis("YUZ_UNUT", "100'e bölmeyi unutur", lambda p: p["m"] * 20 * p["p"]),
     Mis("TUTAR_BOL", "Sayıyı yüzdeye böler", lambda p: F(p["m"] * 20, p["p"])),
     Mis("KALAN", "Yüzdenin tamamlayanını bulur: %(100−p)", lambda p: p["m"] * 20 * (100 - p["p"]) / 100),
     Mis("TOPLA", "Sayıya yüzdeyi ekler", lambda p: p["m"] * 20 + p["p"])),
    max_abs=1000,
))

add(Concept(
    "area_triangle", "Üçgenin alanı", 6,
    "Üçgenin alanı, taban uzunluğu ile yüksekliğin çarpımının yarısıdır.",
    "Yükseklik tabana diktir; yan kenar yükseklik değildir.",
    lambda r: {"a": r.randint(2, 20) * 2, "h": r.randint(2, 15)},
    lambda p: f"{n(p,'a')}*{n(p,'h')}/2",
    lambda p: f"Tabanı {n(p,'a')} cm, bu tabana ait yüksekliği {n(p,'h')} cm olan üçgenin alanı kaç cm²'dir?",
    lambda p, t: [
        ("Taban ile yüksekliği çarp", f"{n(p,'a')}*{n(p,'h')}/2", f"{n(p,'a')*n(p,'h')}/2", "islem"),
        ("Yarısını al", f"{n(p,'a')*n(p,'h')}/2", fmt(t), "islem")],
    (Mis("YARI_UNUT", "Yarısını almayı unutur", lambda p: p["a"] * p["h"]),
     Mis("TOPLA", "Taban ile yüksekliği toplayıp ikiye böler", lambda p: (p["a"] + p["h"]) / 2),
     Mis("CEVRE_GIBI", "Kenarları toplar", lambda p: p["a"] + p["h"] + p["a"]),
     Mis("DORTTE_BIR", "Dörtte birini alır", lambda p: p["a"] * p["h"] / 4)),
))


def _draw_avg(r: random.Random) -> dict[str, int] | None:
    k = r.randint(4, 15)
    vals = sorted(r.randint(2, 30) for _ in range(3))
    last = 4 * k - sum(vals)
    return {"a": vals[0], "b": vals[1], "c": vals[2], "d": last, "k": k} if 1 <= last <= 40 else None


add(Concept(
    "avg", "Aritmetik ortalama", 6,
    "Aritmetik ortalama, sayıların toplamının sayı adedine bölünmesiyle bulunur.",
    "Ortalama, en küçük ve en büyük değer arasında kalır; sonucu buna göre kontrol et.",
    _draw_avg,
    lambda p: f"({n(p,'a')}+{n(p,'b')}+{n(p,'c')}+{n(p,'d')})/4",
    lambda p: f"{n(p,'a')}, {n(p,'b')}, {n(p,'c')} ve {n(p,'d')} sayılarının aritmetik ortalaması kaçtır?",
    lambda p, t: [
        ("Sayıları topla", f"({n(p,'a')}+{n(p,'b')}+{n(p,'c')}+{n(p,'d')})/4",
         f"{4*n(p,'k')}/4", "islem"),
        ("Toplamı sayı adedine (4) böl", f"{4*n(p,'k')}/4", fmt(t), "islem")],
    (Mis("TOPLAM", "Toplamı bölmeden verir", lambda p: p["a"] + p["b"] + p["c"] + p["d"]),
     Mis("ADET_EKSIK", "3'e böler (adedi yanlış sayar)", lambda p: F(n(p, 'k') * 4, 3)),
     Mis("ORTA_UC", "En küçük ve en büyüğün ortasını alır",
         lambda p: (min(p["a"], p["b"], p["c"], p["d"]) + max(p["a"], p["b"], p["c"], p["d"])) / 2),
     Mis("BESE_BOL", "5'e böler", lambda p: F(n(p, 'k') * 4, 5))),
))


# ───────────────────────────── 7. sınıf ─────────────────────────────
def _draw_rat(r: random.Random) -> dict[str, int] | None:
    b, d = r.randint(2, 9), r.randint(2, 9)
    a, c = r.randint(1, 8), r.randint(1, 8)
    return {"a": a, "b": b, "c": c, "d": d} if b != d and F(a, b) != F(c, d) else None


add(Concept(
    "rational_ops", "Rasyonel sayılarla çıkarma", 7,
    "Paydaları farklı rasyonel sayıları çıkarırken önce paydalar eşitlenir; sonuç negatif de olabilir.",
    "Büyük sayıdan küçüğü çıkarırsan sonucun pozitif olacağını unutma; ters durumda sonuç negatiftir.",
    _draw_rat,
    lambda p: f"{n(p,'a')}/{n(p,'b')}-{n(p,'c')}/{n(p,'d')}",
    lambda p: f"{n(p,'a')}/{n(p,'b')} − {n(p,'c')}/{n(p,'d')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Paydaları eşitle", f"{n(p,'a')}/{n(p,'b')}-{n(p,'c')}/{n(p,'d')}",
         f"{n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'d')}-{n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')}", "islem"),
        ("Payları çıkar", f"{n(p,'a')*n(p,'d')}/{n(p,'b')*n(p,'d')}-{n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')}",
         f"{n(p,'a')*n(p,'d')-n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')}", "islem"),
        ("Sadeleştir", f"{n(p,'a')*n(p,'d')-n(p,'c')*n(p,'b')}/{n(p,'b')*n(p,'d')}", fmt(t), "islem")],
    (Mis("PAY_PAYDA_FARK", "Payları ve paydaları ayrı ayrı çıkarır",
         lambda p: F(n(p, 'a') - n(p, 'c'), n(p, 'b') - n(p, 'd'))),
     Mis("ISARET", "Çıkarma sırasını ters alır (işaret hatası)", lambda p: F(n(p, 'c'), n(p, 'd')) - F(n(p, 'a'), n(p, 'b'))),
     Mis("PAYDA_CARP", "Payları çıkarır, paydaları çarpar", lambda p: F(n(p, 'a') - n(p, 'c'), n(p, 'b') * n(p, 'd'))),
     Mis("TOPLAMA", "Çıkarmak yerine toplar", lambda p: F(n(p, 'a'), n(p, 'b')) + F(n(p, 'c'), n(p, 'd')))),
    max_abs=100,
))


def _draw_imd(r: random.Random) -> dict[str, int] | None:
    c = r.randint(2, 9)
    a, b = r.randint(2, 9) * c, r.randint(2, 9)
    return {"a": a, "b": b, "c": c}


add(Concept(
    "int_mul_div", "Tam sayılarda çarpma ve bölme", 7,
    "İşaretleri aynı olan iki tam sayının çarpımı pozitif, farklı olanların çarpımı negatiftir; bölmede de aynı kural geçerlidir.",
    "Önce işaretleri say: iki negatif, pozitif yapar.",
    _draw_imd,
    lambda p: f"(-{n(p,'a')})*(-{n(p,'b')})/{n(p,'c')}",
    lambda p: f"(−{n(p,'a')}) × (−{n(p,'b')}) ÷ {n(p,'c')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("İki negatifin çarpımı pozitiftir", f"(-{n(p,'a')})*(-{n(p,'b')})/{n(p,'c')}",
         f"{n(p,'a')*n(p,'b')}/{n(p,'c')}", "islem"),
        ("Böl", f"{n(p,'a')*n(p,'b')}/{n(p,'c')}", fmt(t), "islem")],
    (Mis("NEGATIF", "İki negatifin çarpımını negatif sanır", lambda p: -p["a"] * p["b"] / p["c"]),
     Mis("BOLME_YOK", "Bölmeyi yapmaz", lambda p: p["a"] * p["b"]),
     Mis("CARP_CARP", "Bölme yerine çarpar", lambda p: p["a"] * p["b"] * p["c"]),
     Mis("TOPLA", "Bölmeyi önce yalnız b'ye uygular", lambda p: p["a"] + p["b"] / p["c"])),
    max_abs=500,
))

add(Concept(
    "exponent_eval", "Üslü ifadenin değeri", 7,
    "a üssü n, a sayısının kendisiyle n kez çarpılması demektir.",
    "Üs, çarpma sayısını gösterir; taban ile üssü çarpma.",
    lambda r: {"a": r.randint(2, 9), "m": r.randint(2, 4)},
    lambda p: f"{n(p,'a')}^{n(p,'m')}",
    lambda p: f"{n(p,'a')}{'²³⁴'[n(p,'m')-2]} ifadesinin değeri kaçtır?",
    lambda p, t: [
        ("Tabanı üs kadar kendisiyle çarp", f"{n(p,'a')}^{n(p,'m')}", "*".join([str(n(p, 'a'))] * n(p, 'm')), "temsil"),
        ("Çarpımı hesapla", "*".join([str(n(p, 'a'))] * n(p, 'm')), fmt(t), "islem")],
    (Mis("CARP", "Taban ile üssü çarpar", lambda p: p["a"] * p["m"]),
     Mis("TERS", "Taban ile üssü yer değiştirir", lambda p: p["m"] ** int(p["a"])),
     Mis("BIR_EKSIK", "Bir çarpan eksik yazar", lambda p: p["a"] ** (int(p["m"]) - 1)),
     Mis("BIR_FAZLA", "Bir çarpan fazla yazar", lambda p: p["a"] ** (int(p["m"]) + 1))),
    max_abs=7000,
))


def _draw_pct_change(r: random.Random) -> dict[str, int] | None:
    return {"m": r.randint(2, 30), "p": r.choice([10, 20, 25, 30, 40, 50])}


add(Concept(
    "percent_change", "Yüzde artış", 7,
    "Bir fiyata %p zam yapılırsa yeni fiyat, eski fiyatın %(100+p)'idir.",
    "Zamlı fiyat, eski fiyattan büyük olmalıdır.",
    _draw_pct_change,
    lambda p: f"{n(p,'m')*20}*(100+{n(p,'p')})/100",
    lambda p: f"{n(p,'m')*20} TL olan bir ürüne %{n(p,'p')} zam yapılırsa yeni fiyat kaç TL olur?",
    lambda p, t: [
        ("Yeni fiyat eski fiyatın %(100+p)'idir", f"{n(p,'m')*20}*(100+{n(p,'p')})/100",
         f"{n(p,'m')*20}*{100+n(p,'p')}/100", "temsil"),
        ("Hesapla", f"{n(p,'m')*20}*{100+n(p,'p')}/100", fmt(t), "islem")],
    (Mis("SADECE_ZAM", "Yalnız zam miktarını verir", lambda p: p["m"] * 20 * p["p"] / 100),
     Mis("INDIRIM", "Zam yerine indirim uygular", lambda p: p["m"] * 20 * (100 - p["p"]) / 100),
     Mis("TOPLA", "Yüzdeyi doğrudan liraya ekler", lambda p: p["m"] * 20 + p["p"]),
     Mis("CARP", "Fiyatı yüzdeyle çarpar", lambda p: p["m"] * 20 * p["p"])),
    max_abs=2000,
))


def _draw_prop(r: random.Random) -> dict[str, int] | None:
    a, u = r.randint(2, 9), r.randint(2, 12)
    c = r.randint(2, 15)
    return {"a": a, "u": u, "c": c} if c != a else None


add(Concept(
    "proportion_direct", "Doğru orantı", 7,
    "Bir çokluk artarken diğeri de aynı oranda artıyorsa çokluklar doğru orantılıdır; birim değeri bulup çarparız.",
    "Önce bire indir, sonra istenen sayıyla çarp.",
    _draw_prop,
    lambda p: f"{n(p,'a')*n(p,'u')}*{n(p,'c')}/{n(p,'a')}",
    lambda p: f"{n(p,'a')} defterin fiyatı {n(p,'a')*n(p,'u')} TL ise {n(p,'c')} defterin fiyatı kaç TL'dir?",
    lambda p, t: [
        ("Bir defterin fiyatını bul", f"{n(p,'a')*n(p,'u')}*{n(p,'c')}/{n(p,'a')}", f"{n(p,'u')}*{n(p,'c')}", "temsil"),
        ("İstenen sayıyla çarp", f"{n(p,'u')}*{n(p,'c')}", fmt(t), "islem")],
    (Mis("TERS_ORANTI", "Ters orantı kurar", lambda p: p["a"] * p["u"] * p["a"] / p["c"]),
     Mis("EKLEMELI", "Fark kadar toplayarak (toplamsal) düşünür", lambda p: p["a"] * p["u"] + (p["c"] - p["a"])),
     Mis("BIRIM_YOK", "Bir birim fiyatı yerine toplam fiyatı kullanır", lambda p: p["a"] * p["u"] * p["c"]),
     Mis("SADECE_BIRIM", "Birim fiyatta durur", lambda p: p["u"])),
    max_abs=2000,
))


def _draw_inv(r: random.Random) -> dict[str, int] | None:
    a, b = r.choice([2, 3, 4, 5, 6, 8, 10, 12]), r.randint(2, 15)
    c = r.choice([x for x in (1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 20) if x != a and (a * b) % x == 0] or [0])
    return {"a": a, "b": b, "c": c} if c else None


add(Concept(
    "proportion_inverse", "Ters orantı", 7,
    "Bir çokluk artarken diğeri azalıyor ve çarpımları sabit kalıyorsa çokluklar ters orantılıdır.",
    "İşçi sayısı artarsa iş daha kısa sürede biter: çarpım sabittir.",
    _draw_inv,
    lambda p: f"{n(p,'a')}*{n(p,'b')}/{n(p,'c')}",
    lambda p: f"{n(p,'a')} işçi bir işi {n(p,'b')} günde bitiriyor. Aynı verimle {n(p,'c')} işçi aynı işi kaç günde bitirir?",
    lambda p, t: [
        ("Toplam iş miktarını (işçi × gün) bul", f"{n(p,'a')}*{n(p,'b')}/{n(p,'c')}",
         f"{n(p,'a')*n(p,'b')}/{n(p,'c')}", "temsil"),
        ("Yeni işçi sayısına böl", f"{n(p,'a')*n(p,'b')}/{n(p,'c')}", fmt(t), "islem")],
    (Mis("DOGRU", "Doğru orantı kurar", lambda p: p["b"] * p["c"] / p["a"]),
     Mis("CARPIM", "Üç sayıyı çarpar", lambda p: p["a"] * p["b"] * p["c"]),
     Mis("FARK", "Toplamsal düşünür: gün sayısına işçi farkını ekler", lambda p: p["b"] + (p["a"] - p["c"])),
     Mis("TOPLAM_IS", "Toplam işi bölmeden verir", lambda p: p["a"] * p["b"])),
))


def _draw_both(r: random.Random) -> dict[str, int] | None:
    c, _k = r.randint(1, 6), r.randint(1, 9)
    a, x = c + r.randint(1, 6), r.randint(1, 12)
    b, d = r.randint(1, 20), 0
    d = (a - c) * x + b
    return {"a": a, "b": b, "c": c, "d": d, "x": x}


add(Concept(
    "eq_both_sides", "İki tarafta bilinmeyen olan denklem", 7,
    "Bilinmeyenli terimleri bir tarafa, sabitleri diğer tarafa toplayıp katsayıya böleriz.",
    "Terimi diğer tarafa geçirirken işaretini değiştirmeyi unutma.",
    _draw_both,
    lambda p: f"{n(p,'a')}*x+{n(p,'b')}={n(p,'c')}*x+{n(p,'d')}",
    lambda p: f"{n(p,'a')}x + {n(p,'b')} = {n(p,'c')}x + {n(p,'d')} denkleminde x kaçtır?",
    lambda p, t: [
        ("Bilinmeyenli terimleri sola topla", f"{n(p,'a')}*x+{n(p,'b')}={n(p,'c')}*x+{n(p,'d')}",
         f"{n(p,'a')-n(p,'c')}*x+{n(p,'b')}={n(p,'d')}", "islem"),
        ("Sabiti sağa geçir", f"{n(p,'a')-n(p,'c')}*x+{n(p,'b')}={n(p,'d')}",
         f"{n(p,'a')-n(p,'c')}*x={n(p,'d')-n(p,'b')}", "islem"),
        ("Katsayıya böl", f"{n(p,'a')-n(p,'c')}*x={n(p,'d')-n(p,'b')}", f"x={n(p,'x')}", "islem")],
    (Mis("SABIT_ISARET", "Sabit terimi işaret değiştirmeden geçirir",
         lambda p: F(n(p, 'd') + n(p, 'b'), n(p, 'a') - n(p, 'c'))),
     Mis("KATSAYI_TOPLA", "Katsayıları çıkarmak yerine toplar", lambda p: F(n(p, 'd') - n(p, 'b'), n(p, 'a') + n(p, 'c'))),
     Mis("ISARET", "Her iki tarafın işaretini ters yazar", lambda p: F(n(p, 'b') - n(p, 'd'), n(p, 'a') - n(p, 'c'))),
     Mis("KATSAYI_UNUT", "Katsayıya bölmez", lambda p: p["d"] - p["b"])),
    kind="equation", max_abs=200,
))

add(Concept(
    "subst_value", "Cebirsel ifadenin değeri", 7,
    "Bir cebirsel ifadenin değerini bulmak için bilinmeyenin yerine verilen sayı yazılır ve işlemler sırayla yapılır.",
    "Yerine yazdıktan sonra çarpma önceliğini hatırla.",
    lambda r: {"a": r.randint(3, 9), "b": r.randint(1, 15), "c": r.randint(1, 2), "k": r.randint(2, 9)},
    lambda p: f"{n(p,'a')}*{n(p,'k')}+{n(p,'b')}-{n(p,'c')}*{n(p,'k')}",
    lambda p: f"x = {n(p,'k')} için {n(p,'a')}x + {n(p,'b')} − {n(p,'c')}x ifadesinin değeri kaçtır?",
    lambda p, t: [
        ("x yerine değeri yaz", f"{n(p,'a')}*{n(p,'k')}+{n(p,'b')}-{n(p,'c')}*{n(p,'k')}",
         f"{n(p,'a')*n(p,'k')}+{n(p,'b')}-{n(p,'c')*n(p,'k')}", "islem"),
        ("İşlemleri soldan sağa yap", f"{n(p,'a')*n(p,'k')}+{n(p,'b')}-{n(p,'c')*n(p,'k')}", fmt(t), "islem")],
    (Mis("TOPLA_UC", "Üçüncü terimi toplar", lambda p: p["a"] * p["k"] + p["b"] + p["c"] * p["k"]),
     Mis("KATSAYI_KAYIP", "x yerine yalnız ilk terime değer yazar", lambda p: p["a"] * p["k"] + p["b"] - p["c"]),
     Mis("YAN_YANA", "Katsayı ile değeri yan yana yazar (örn. 3x → 3 ve 4 → 34)",
         lambda p: p["a"] * 10 + p["k"] + p["b"] - p["c"] * p["k"]),
     Mis("PARANTEZ", "Çıkarmayı sabit terime uygular: (a x + b − c) x", lambda p: (p["a"] * p["k"] + p["b"] - p["c"]) * p["k"])),
    max_abs=200,
))

add(Concept(
    "circle_circ", "Çemberin çevresi", 7,
    "Çemberin çevresi 2 × π × r formülüyle bulunur; bu sorularda π = 3 alınır.",
    "Çevre, yarıçapla birlikte artan bir uzunluktur; alan formülüyle karıştırma.",
    lambda r: {"r": r.randint(2, 20)},
    lambda p: f"2*3*{n(p,'r')}",
    lambda p: f"Yarıçapı {n(p,'r')} cm olan çemberin çevresi kaç cm'dir? (π = 3 alınız.)",
    lambda p, t: [
        ("Formülde yerine yaz: 2 × π × r", f"2*3*{n(p,'r')}", f"6*{n(p,'r')}", "islem"),
        ("Çarp", f"6*{n(p,'r')}", fmt(t), "islem")],
    (Mis("ALAN", "Çevre yerine alan formülünü kullanır: π × r²", lambda p: 3 * p["r"] * p["r"]),
     Mis("IKI_UNUT", "2 ile çarpmayı unutur", lambda p: 3 * p["r"]),
     Mis("CAP", "Yarıçap yerine çapı kullanır: 2 × π × 2r", lambda p: 12 * p["r"]),
     Mis("PI_UNUT", "π'yi yazmaz", lambda p: 2 * p["r"])),
))

add(Concept(
    "circle_area", "Dairenin alanı", 7,
    "Dairenin alanı π × r × r formülüyle bulunur; bu sorularda π = 3 alınır.",
    "r² demek r × r demektir; r × 2 değildir.",
    lambda r: {"r": r.randint(2, 25)},
    lambda p: f"3*{n(p,'r')}*{n(p,'r')}",
    lambda p: f"Yarıçapı {n(p,'r')} cm olan dairenin alanı kaç cm²'dir? (π = 3 alınız.)",
    lambda p, t: [
        ("Formülde yerine yaz: π × r × r", f"3*{n(p,'r')}*{n(p,'r')}", f"3*{n(p,'r')*n(p,'r')}", "islem"),
        ("Çarp", f"3*{n(p,'r')*n(p,'r')}", fmt(t), "islem")],
    (Mis("CEVRE", "Alan yerine çevre formülünü kullanır", lambda p: 6 * p["r"]),
     Mis("KARE_UNUT", "r'nin karesini almaz", lambda p: 3 * p["r"]),
     Mis("R_IKI", "r² yerine 2r yazar", lambda p: 3 * 2 * p["r"]),
     Mis("CAP_KARE", "Çapın karesini kullanır", lambda p: 3 * 4 * p["r"] * p["r"])),
    max_abs=2000,
))


def _draw_tri(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(30, 80), r.randint(30, 80)
    return {"a": a, "b": b} if a + b < 170 and a != b else None


add(Concept(
    "angle_sum_triangle", "Üçgenin iç açıları toplamı", 7,
    "Bir üçgenin iç açılarının ölçüleri toplamı 180°'dir.",
    "Üçüncü açı, 180°'den bilinen iki açının toplamı çıkarılarak bulunur.",
    _draw_tri,
    lambda p: f"180-{n(p,'a')}-{n(p,'b')}",
    lambda p: f"İki iç açısı {n(p,'a')}° ve {n(p,'b')}° olan üçgenin üçüncü açısı kaç derecedir?",
    lambda p, t: [
        ("Bilinen açıları topla", f"180-{n(p,'a')}-{n(p,'b')}", f"180-{n(p,'a')+n(p,'b')}", "islem"),
        ("180°'den çıkar", f"180-{n(p,'a')+n(p,'b')}", fmt(t), "islem")],
    (Mis("TOPLAM", "Bilinen iki açıyı toplayıp cevap sanır", lambda p: p["a"] + p["b"]),
     Mis("UC_YUZ_ALTMIS", "180 yerine 360 kullanır (dörtgen)", lambda p: 360 - p["a"] - p["b"]),
     Mis("TEK_ACI", "Yalnız bir açıyı çıkarır", lambda p: 180 - p["a"]),
     Mis("DOKSAN", "180 yerine 90 kullanır", lambda p: 90 - p["a"] + p["b"])),
    max_abs=400,
))

add(Concept(
    "pattern_nth", "Sayı örüntüsünün genel terimi", 7,
    "Ardışık terimleri arasındaki fark sabit olan örüntüde n. terim, ilk terim + (n − 1) × fark ile bulunur.",
    "İlk terim 0. adım değil 1. adımdır; bu yüzden (n − 1) çarpılır.",
    lambda r: {"a": r.randint(2, 15), "d": r.randint(2, 9), "m": r.randint(8, 30)},
    lambda p: f"{n(p,'a')}+({n(p,'m')}-1)*{n(p,'d')}",
    lambda p: (f"Örüntü: {n(p,'a')}, {n(p,'a')+n(p,'d')}, {n(p,'a')+2*n(p,'d')}, {n(p,'a')+3*n(p,'d')}, … "
               f"Bu örüntünün {n(p,'m')}. terimi kaçtır?"),
    lambda p, t: [
        ("Ortak farkı bul", f"{n(p,'a')}+({n(p,'m')}-1)*{n(p,'d')}", f"{n(p,'a')}+{n(p,'m')-1}*{n(p,'d')}", "temsil"),
        ("Çarp ve ilk terime ekle", f"{n(p,'a')}+{n(p,'m')-1}*{n(p,'d')}", fmt(t), "islem")],
    (Mis("N_CARP", "(n − 1) yerine n kullanır", lambda p: p["a"] + p["m"] * p["d"]),
     Mis("ILK_YOK", "İlk terimi eklemeyi unutur", lambda p: (p["m"] - 1) * p["d"]),
     Mis("TERIM_CARP", "n ile ilk terimi çarpar", lambda p: p["a"] * p["m"]),
     Mis("FARK_TOPLA", "Farkı terim numarasına ekler", lambda p: p["m"] + p["d"])),
    max_abs=500,
))

# ───────────────────────────── 8. sınıf ─────────────────────────────
add(Concept(
    "sqrt_eval", "Karekök", 8,
    "Karekök, karesi verilen sayıya eşit olan pozitif sayıdır: √49 = 7, çünkü 7 × 7 = 49.",
    "Karekök almak ikiye bölmek değildir.",
    lambda r: {"r": r.randint(2, 25)},
    lambda p: f"{n(p,'r')*n(p,'r')}^(1/2)",
    lambda p: f"√{n(p,'r')*n(p,'r')} işleminin sonucu kaçtır?",
    lambda p, t: [
        (f"{n(p,'r')} × {n(p,'r')} = {n(p,'r')*n(p,'r')} olduğunu fark et", f"{n(p,'r')}*{n(p,'r')}",
         f"{n(p,'r')*n(p,'r')}", "temsil"),
        ("Karekök, karesi bu sayıya eşit pozitif sayıdır", f"{n(p,'r')*n(p,'r')}^(1/2)", fmt(t), "muhakeme")],
    (Mis("IKIYE_BOL", "Sayıyı ikiye böler", lambda p: p["r"] * p["r"] / 2),
     Mis("KARE", "Kök yerine sayının kendisini yazar", lambda p: p["r"] * p["r"]),
     Mis("IKI_KATI", "Köke 2 ile çarpar", lambda p: 2 * p["r"]),
     Mis("DORDE_BOL", "Sayıyı dörde böler", lambda p: p["r"] * p["r"] / 4)),
    max_abs=700,
))

add(Concept(
    "exp_laws", "Üslü sayılarda çarpma", 8,
    "Tabanları aynı olan üslü sayılar çarpılırken üsler toplanır: aᵐ × aⁿ = aᵐ⁺ⁿ.",
    "Üsler toplanır, tabanlar çarpılmaz.",
    lambda r: {"a": r.choice([2, 3]), "m": r.randint(1, 4), "k": r.randint(1, 4)},
    lambda p: f"{n(p,'a')}^{n(p,'m')+n(p,'k')}",
    lambda p: f"{n(p,'a')}^{n(p,'m')} × {n(p,'a')}^{n(p,'k')} işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Tabanlar aynı olduğundan üsleri topla", f"{n(p,'a')**n(p,'m')}*{n(p,'a')**n(p,'k')}",
         f"{n(p,'a')}^{n(p,'m')+n(p,'k')}", "muhakeme"),
        ("Değeri hesapla", f"{n(p,'a')}^{n(p,'m')+n(p,'k')}", fmt(t), "islem")],
    (Mis("US_CARP", "Üsleri çarpar", lambda p: p["a"] ** int(p["m"] * p["k"])),
     Mis("TABAN_CARP", "Tabanları çarpıp üsleri toplar", lambda p: (p["a"] * p["a"]) ** int(p["m"] + p["k"])),
     Mis("TOPLA", "Üslü sayıları ayrı ayrı toplar", lambda p: p["a"] ** int(p["m"]) + p["a"] ** int(p["k"])),
     Mis("US_EKLE", "Bir üs fazla ekler", lambda p: p["a"] ** int(p["m"] + p["k"] + 1))),
    max_abs=600,
))


def _draw_pyth(r: random.Random) -> dict[str, int] | None:
    a, b, c = r.choice([(3, 4, 5), (5, 12, 13), (8, 15, 17), (7, 24, 25), (20, 21, 29), (9, 40, 41)])
    k = r.randint(1, 3)
    return {"a": a * k, "b": b * k, "c": c * k}


add(Concept(
    "pythagoras", "Pisagor bağıntısı", 8,
    "Dik üçgende hipotenüsün karesi, dik kenarların kareleri toplamına eşittir: c² = a² + b².",
    "Hipotenüs her zaman dik açının karşısındaki en uzun kenardır.",
    _draw_pyth,
    lambda p: f"({n(p,'a')*n(p,'a')}+{n(p,'b')*n(p,'b')})^(1/2)",
    lambda p: f"Dik kenarları {n(p,'a')} cm ve {n(p,'b')} cm olan dik üçgenin hipotenüsü kaç cm'dir?",
    lambda p, t: [
        ("Dik kenarların karelerini topla", f"({n(p,'a')*n(p,'a')}+{n(p,'b')*n(p,'b')})^(1/2)",
         f"({n(p,'a')*n(p,'a')+n(p,'b')*n(p,'b')})^(1/2)", "islem"),
        ("Karekökünü al", f"({n(p,'a')*n(p,'a')+n(p,'b')*n(p,'b')})^(1/2)", fmt(t), "islem")],
    (Mis("TOPLA", "Dik kenarları toplar", lambda p: p["a"] + p["b"]),
     Mis("KARE_TOPLAM", "Kareköke almayı unutur", lambda p: p["a"] * p["a"] + p["b"] * p["b"]),
     Mis("FARK", "Dik kenarların farkını alır", lambda p: abs(p["b"] - p["a"])),
     Mis("ORTALAMA", "Dik kenarların ortalamasını alır", lambda p: (p["a"] + p["b"]) / 2),
     Mis("CARPIM", "Dik kenarları çarpar", lambda p: p["a"] * p["b"])),
    max_abs=1000,
))


def _draw_prob(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(1, 12), r.randint(1, 12)
    return {"a": a, "b": b} if a != b else None


add(Concept(
    "prob_simple", "Basit olayın olasılığı", 8,
    "Bir olayın olasılığı, istenen durum sayısının tüm durum sayısına oranıdır.",
    "Payda, tüm durumların sayısıdır; istenmeyen durumlar da paydaya girer.",
    _draw_prob,
    lambda p: f"{n(p,'a')}/({n(p,'a')}+{n(p,'b')})",
    lambda p: (f"Bir torbada {n(p,'a')} kırmızı ve {n(p,'b')} mavi bilye vardır. Torbadan rastgele çekilen bir bilyenin "
               "kırmızı olma olasılığı kaçtır?"),
    lambda p, t: [
        ("Tüm durum sayısını bul", f"{n(p,'a')}/({n(p,'a')}+{n(p,'b')})", f"{n(p,'a')}/{n(p,'a')+n(p,'b')}", "temsil"),
        ("Sadeleştir", f"{n(p,'a')}/{n(p,'a')+n(p,'b')}", fmt(t), "islem")],
    (Mis("ORAN", "İstenen durumu istenmeyene oranlar: a/b", lambda p: F(n(p, 'a'), n(p, 'b'))),
     Mis("TERS_OLAYI", "İstenmeyen olayın olasılığını verir", lambda p: F(n(p, 'b'), n(p, 'a') + n(p, 'b'))),
     Mis("TEK_DURUM", "Her durumu eşit sayar: 1/(a+b)", lambda p: F(1, n(p, 'a') + n(p, 'b'))),
     Mis("PAYDA_FARK", "Paydayı a−b alır", lambda p: F(n(p, 'a'), abs(n(p, 'a') - n(p, 'b'))))),
))


def _draw_slope(r: random.Random) -> dict[str, int] | None:
    x1, y1 = r.randint(0, 6), r.randint(0, 10)
    dx = r.randint(1, 6)
    m = r.randint(1, 5)
    return {"x1": x1, "y1": y1, "x2": x1 + dx, "y2": y1 + m * dx}


add(Concept(
    "linear_slope", "Doğrunun eğimi", 8,
    "İki noktadan geçen doğrunun eğimi, y değerlerinin farkının x değerlerinin farkına oranıdır.",
    "Eğim = dikey değişim ÷ yatay değişim. Farkları aynı sırayla al.",
    _draw_slope,
    lambda p: f"({n(p,'y2')}-{n(p,'y1')})/({n(p,'x2')}-{n(p,'x1')})",
    lambda p: f"A({n(p,'x1')}, {n(p,'y1')}) ve B({n(p,'x2')}, {n(p,'y2')}) noktalarından geçen doğrunun eğimi kaçtır?",
    lambda p, t: [
        ("y'lerin ve x'lerin farkını al", f"({n(p,'y2')}-{n(p,'y1')})/({n(p,'x2')}-{n(p,'x1')})",
         f"{n(p,'y2')-n(p,'y1')}/{n(p,'x2')-n(p,'x1')}", "islem"),
        ("Böl", f"{n(p,'y2')-n(p,'y1')}/{n(p,'x2')-n(p,'x1')}", fmt(t), "islem")],
    (Mis("TERS_ORAN", "x farkını y farkına böler", lambda p: F(n(p, 'x2') - n(p, 'x1'), n(p, 'y2') - n(p, 'y1'))),
     Mis("KARISIK_SIRA", "Farkları ters sırada alır", lambda p: F(n(p, 'y1') - n(p, 'y2'), n(p, 'x2') - n(p, 'x1'))),
     Mis("TOPLA", "Fark yerine toplam kullanır", lambda p: F(n(p, 'y2') + n(p, 'y1'), n(p, 'x2') + n(p, 'x1'))),
     Mis("YALNIZ_Y", "Yalnız y farkını verir", lambda p: p["y2"] - p["y1"])),
    max_abs=100,
))

add(Concept(
    "identity_eval", "Tam kare özdeşliği", 8,
    "(a + b)² = a² + 2ab + b² özdeşliği, toplamın karesini açmaya yarar.",
    "(a + b)² ile a² + b² aynı değildir: ortadaki 2ab terimi eksik kalmasın.",
    lambda r: {"a": r.randint(2, 12), "b": r.randint(2, 12)},
    lambda p: f"({n(p,'a')}+{n(p,'b')})^2",
    lambda p: f"({n(p,'a')} + {n(p,'b')})² işleminin sonucu kaçtır?",
    lambda p, t: [
        ("Toplamı hesapla", f"({n(p,'a')}+{n(p,'b')})^2", f"{n(p,'a')+n(p,'b')}^2", "islem"),
        ("Karesini al", f"{n(p,'a')+n(p,'b')}^2", fmt(t), "islem")],
    (Mis("KARELER", "Kareleri ayrı ayrı toplar: a² + b²", lambda p: p["a"] ** 2 + p["b"] ** 2),
     Mis("ORTA_YARI", "Ortadaki terimi ab alır: a² + ab + b²", lambda p: p["a"] ** 2 + p["a"] * p["b"] + p["b"] ** 2),
     Mis("IKI_CARP", "Toplamı ikiyle çarpar", lambda p: 2 * (p["a"] + p["b"])),
     Mis("FARK_KARE", "Çıkarma özdeşliğini uygular: a² − 2ab + b²", lambda p: (p["a"] - p["b"]) ** 2)),
    max_abs=1000,
))

add(Concept(
    "volume_prism", "Dikdörtgenler prizmasının hacmi", 8,
    "Dikdörtgenler prizmasının hacmi, taban alanı ile yüksekliğin çarpımıdır: uzunluk × genişlik × yükseklik.",
    "Hacim birimi küptür: cm³. Yüzey alanı ayrı bir kavramdır.",
    lambda r: {"a": r.randint(2, 12), "b": r.randint(2, 10), "h": r.randint(2, 10)},
    lambda p: f"{n(p,'a')}*{n(p,'b')}*{n(p,'h')}",
    lambda p: f"Boyutları {n(p,'a')} cm, {n(p,'b')} cm ve {n(p,'h')} cm olan dikdörtgenler prizmasının hacmi kaç cm³'tür?",
    lambda p, t: [
        ("Taban alanını bul", f"{n(p,'a')}*{n(p,'b')}*{n(p,'h')}", f"{n(p,'a')*n(p,'b')}*{n(p,'h')}", "islem"),
        ("Yükseklikle çarp", f"{n(p,'a')*n(p,'b')}*{n(p,'h')}", fmt(t), "islem")],
    (Mis("YUZEY", "Hacim yerine yüzey alanını hesaplar",
         lambda p: 2 * (p["a"] * p["b"] + p["b"] * p["h"] + p["a"] * p["h"])),
     Mis("TOPLA", "Boyutları toplar", lambda p: p["a"] + p["b"] + p["h"]),
     Mis("PIRAMIT", "Üçe böler (piramit hacmi)", lambda p: p["a"] * p["b"] * p["h"] / 3),
     Mis("TABAN", "Yalnız taban alanını verir", lambda p: p["a"] * p["b"])),
    max_abs=1500,
))


def _draw_ineq(r: random.Random) -> dict[str, int] | None:
    a, k, b = r.randint(2, 9), r.randint(3, 12), r.randint(1, 15)
    return {"a": a, "b": b, "c": a * k + b, "k": k}


add(Concept(
    "inequality", "Birinci dereceden eşitsizlik", 8,
    "Eşitsizlik de denklem gibi çözülür; sonuçta x'in alabileceği değerler aralığı bulunur. '<' ise sınır değerin kendisi çözüm değildir.",
    "x < 5 ise sağlayan en büyük doğal sayı 4'tür; 5 değildir.",
    _draw_ineq,
    lambda p: f"({n(p,'c')}-{n(p,'b')})/{n(p,'a')}-1",
    lambda p: f"{n(p,'a')}x + {n(p,'b')} < {n(p,'c')} eşitsizliğini sağlayan en büyük doğal sayı x kaçtır?",
    lambda p, t: [
        ("Sabiti karşı tarafa at", f"({n(p,'c')}-{n(p,'b')})/{n(p,'a')}-1", f"{n(p,'k')}-1", "islem"),
        (f"x < {n(p,'k')} olduğundan en büyük doğal sayı bir eksiğidir", f"{n(p,'k')}-1", fmt(t), "muhakeme")],
    (Mis("ESIT_DAHIL", "Sınır değeri de çözüm sayar (x ≤ k)", lambda p: p["k"]),
     Mis("ISARET", "Sabiti işaret değiştirmeden geçirir", lambda p: F(n(p, 'c') + n(p, 'b'), n(p, 'a')) - 1),
     Mis("KATSAYI_UNUT", "Katsayıya bölmez", lambda p: p["c"] - p["b"] - 1),
     Mis("BIR_FAZLA", "Sınır değerin bir fazlasını alır", lambda p: p["k"] + 1)),
    max_abs=200,
))

# ───────────────────────────── LGS tarzı problemler ─────────────────────────────
add(Concept(
    "lgs_age", "LGS: Yaş problemi", 8,
    "Yaş problemlerinde bilinmeyene x denir, ilişkiler denkleme dönüştürülür ve denklem çözülür.",
    "Katını x'in katı olarak yaz; toplamı denklemin diğer tarafına koy.",
    lambda r: {"k": r.randint(3, 6), "x": r.randint(5, 14)},
    lambda p: f"x+{n(p,'k')}*x={(n(p,'k')+1)*n(p,'x')}",
    lambda p: (f"Bir annenin yaşı kızının yaşının {n(p,'k')} katıdır. İkisinin yaşları toplamı {(n(p,'k')+1)*n(p,'x')} "
               "ise kızın yaşı kaçtır?"),
    lambda p, t: [
        ("Kızın yaşına x de; denklemi kur", f"x+{n(p,'k')}*x={(n(p,'k')+1)*n(p,'x')}",
         f"{n(p,'k')+1}*x={(n(p,'k')+1)*n(p,'x')}", "temsil"),
        ("Katsayıya böl", f"{n(p,'k')+1}*x={(n(p,'k')+1)*n(p,'x')}", f"x={n(p,'x')}", "islem")],
    (Mis("KATSAYI_YANLIS", "Toplamı yalnız k katsayısına böler", lambda p: F((n(p, 'k') + 1) * n(p, 'x'), n(p, 'k'))),
     Mis("FARK", "Toplam yerine farkı alır", lambda p: F((n(p, 'k') + 1) * n(p, 'x'), n(p, 'k') - 1)),
     Mis("ANNE", "Annenin yaşını bulur", lambda p: p["k"] * p["x"]),
     Mis("CIKAR", "Toplamdan katı çıkarır", lambda p: (p["k"] + 1) * p["x"] - p["k"])),
    kind="equation", level="muhakeme", max_abs=200,
))


def _draw_speed(r: random.Random) -> dict[str, int] | None:
    v1, v2 = r.choice([40, 50, 60, 70, 80, 90]), r.choice([30, 45, 60, 75, 100])
    t1, t2 = r.randint(1, 4), r.randint(1, 4)
    return {"v1": v1, "t1": t1, "v2": v2, "t2": t2} if v1 != v2 else None


add(Concept(
    "lgs_speed", "LGS: Hız-yol-zaman problemi", 8,
    "Yol = hız × zaman. Farklı hızlarla giden bir aracın toplam yolu, her etabın yolunun toplamıdır.",
    "Hızları toplayıp ortalama almak yanlıştır; her etabın yolunu ayrı bul.",
    _draw_speed,
    lambda p: f"{n(p,'v1')}*{n(p,'t1')}+{n(p,'v2')}*{n(p,'t2')}",
    lambda p: (f"Bir araç önce saatte {n(p,'v1')} km hızla {n(p,'t1')} saat, sonra saatte {n(p,'v2')} km hızla "
               f"{n(p,'t2')} saat gidiyor. Araç toplam kaç km yol alır?"),
    lambda p, t: [
        ("Her etabın yolunu hız × zaman ile bul", f"{n(p,'v1')}*{n(p,'t1')}+{n(p,'v2')}*{n(p,'t2')}",
         f"{n(p,'v1')*n(p,'t1')}+{n(p,'v2')*n(p,'t2')}", "temsil"),
        ("Yolları topla", f"{n(p,'v1')*n(p,'t1')}+{n(p,'v2')*n(p,'t2')}", fmt(t), "islem")],
    (Mis("HIZ_TOPLA", "Hızları toplayıp toplam süreyle çarpar", lambda p: (p["v1"] + p["v2"]) * (p["t1"] + p["t2"])),
     Mis("ORTALAMA_HIZ", "Hızların ortalamasını toplam süreyle çarpar",
         lambda p: (p["v1"] + p["v2"]) / 2 * (p["t1"] + p["t2"])),
     Mis("ILK_ETAP", "Yalnız ilk etabı hesaplar", lambda p: p["v1"] * p["t1"]),
     Mis("SURE_YOK", "Hızları toplar", lambda p: p["v1"] + p["v2"])),
    level="muhakeme", max_abs=1200,
))


def _draw_disc(r: random.Random) -> dict[str, int] | None:
    p1, p2 = r.choice([10, 20, 30, 40, 50]), r.choice([10, 20, 25, 50])
    return {"m": r.randint(1, 8), "p": p1, "q": p2}


add(Concept(
    "lgs_discount2", "LGS: Ardışık indirim", 8,
    "Ardışık indirimlerde ikinci indirim, ilk indirimden sonraki yeni fiyat üzerinden hesaplanır; indirimler toplanmaz.",
    "%20 ve %10 ardışık indirim, %30 indirim demek değildir.",
    _draw_disc,
    lambda p: f"{n(p,'m')*100}*(100-{n(p,'p')})*(100-{n(p,'q')})/10000",
    lambda p: (f"Etiket fiyatı {n(p,'m')*100} TL olan bir ürüne önce %{n(p,'p')}, ardından yeni fiyat üzerinden "
               f"%{n(p,'q')} indirim yapılıyor. Son fiyat kaç TL olur?"),
    lambda p, t: [
        ("İlk indirimden sonra fiyatın %(100−p)'i kalır", f"{n(p,'m')*100}*(100-{n(p,'p')})*(100-{n(p,'q')})/10000",
         f"{n(p,'m')}*(100-{n(p,'p')})*(100-{n(p,'q')})/100", "temsil"),
        ("İkinci indirimi yeni fiyata uygula ve hesapla",
         f"{n(p,'m')}*(100-{n(p,'p')})*(100-{n(p,'q')})/100", fmt(t), "islem")],
    (Mis("TOPLAM_INDIRIM", "İndirimleri toplar: %(p+q)", lambda p: p["m"] * 100 * (100 - p["p"] - p["q"]) / 100),
     Mis("SADECE_ILK", "Yalnız ilk indirimi uygular", lambda p: p["m"] * 100 * (100 - p["p"]) / 100),
     Mis("ILK_FIYAT_UZERINDEN", "İkinci indirimi de ilk fiyat üzerinden hesaplar",
         lambda p: p["m"] * 100 - p["m"] * p["p"] - p["m"] * p["q"]),
     Mis("INDIRIM_TUTARI", "Toplam indirim tutarını son fiyat sanır",
         lambda p: p["m"] * 100 - p["m"] * 100 * (100 - p["p"]) * (100 - p["q"]) / 10000)),
    level="muhakeme", max_abs=900,
))


def _draw_work(r: random.Random) -> dict[str, int] | None:
    a, b = r.choice([(6, 3), (12, 4), (20, 5), (30, 6), (12, 6), (15, 10), (60, 20), (24, 8), (18, 9), (40, 10), (36, 9),
                    (10, 15), (20, 30), (12, 24), (4, 12), (6, 12), (10, 40), (21, 28), (8, 24), (15, 30),
                    (14, 35)])
    return {"a": a, "b": b} if r.random() < 2 else None


add(Concept(
    "lgs_work", "LGS: İşçi-havuz problemi", 8,
    "Bir işi tek başına a günde bitirenin günlük işi 1/a'dır. Birlikte çalışanların günlük işleri toplanır; toplam iş 1'e bölünür.",
    "Günleri toplamak değil, günlük iş oranlarını toplamak gerekir.",
    _draw_work,
    lambda p: f"1/(1/{n(p,'a')}+1/{n(p,'b')})",
    lambda p: (f"Bir işi Ali tek başına {n(p,'a')} günde, Veli tek başına {n(p,'b')} günde bitirebiliyor. "
               "İkisi birlikte çalışırsa işi kaç günde bitirir?"),
    lambda p, t: [
        ("Günlük işleri topla: 1/a + 1/b", f"1/(1/{n(p,'a')}+1/{n(p,'b')})",
         f"1/({n(p,'a')+n(p,'b')}/{n(p,'a')*n(p,'b')})", "temsil"),
        ("Toplam işi (1) günlük işe böl", f"1/({n(p,'a')+n(p,'b')}/{n(p,'a')*n(p,'b')})", fmt(t), "islem")],
    (Mis("ORTALAMA", "Günlerin ortalamasını alır", lambda p: (p["a"] + p["b"]) / 2),
     Mis("TOPLA", "Günleri toplar", lambda p: p["a"] + p["b"]),
     Mis("EN_AZ", "Hızlı olanın süresini kullanır", lambda p: min(p["a"], p["b"])),
     Mis("CARPIM", "Günleri çarpar", lambda p: p["a"] * p["b"])),
    level="muhakeme", max_abs=1000,
))


def _draw_share(r: random.Random) -> dict[str, int] | None:
    a, b = r.randint(1, 6), r.randint(2, 8)
    return {"a": a, "b": b, "u": r.randint(2, 15)} if a != b else None


add(Concept(
    "lgs_share", "LGS: Orantılı paylaştırma", 8,
    "Toplam, a:b oranında paylaştırılıyorsa toplam a + b eş parçaya bölünür; her pay kendi parça sayısıyla çarpılır.",
    "Parça sayısı, oranların toplamıdır.",
    _draw_share,
    lambda p: f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*{n(p,'a')}/({n(p,'a')}+{n(p,'b')})",
    lambda p: (f"{n(p,'u')*(n(p,'a')+n(p,'b'))} TL, Ece ile Mert'e {n(p,'a')}:{n(p,'b')} oranında paylaştırılıyor. "
               "Ece kaç TL alır?"),
    lambda p, t: [
        ("Toplam parça sayısını bul: a + b", f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*{n(p,'a')}/({n(p,'a')}+{n(p,'b')})",
         f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*{n(p,'a')}/{n(p,'a')+n(p,'b')}", "temsil"),
        ("Bir parçanın değeriyle Ece'nin parça sayısını çarp",
         f"{n(p,'u')*(n(p,'a')+n(p,'b'))}*{n(p,'a')}/{n(p,'a')+n(p,'b')}", fmt(t), "islem")],
    (Mis("ORANA_BOL", "Toplamı yalnız b'ye böler", lambda p: p["u"] * (p["a"] + p["b"]) * p["a"] / p["b"]),
     Mis("DIGER_PAY", "Mert'in payını verir", lambda p: p["u"] * p["b"]),
     Mis("YARI", "Toplamı eşit paylaştırır", lambda p: p["u"] * (p["a"] + p["b"]) / 2),
     Mis("ORAN_CARP", "Toplamı oranla çarpar", lambda p: p["u"] * (p["a"] + p["b"]) * p["a"])),
    level="muhakeme", max_abs=3000,
))
