"""Öğrenciye dönük çözüm paketi: kademeli ipucu, adım adım çözümler, şık şık yanılgı açıklaması, video çözüm.

Tümü soru verisinden (doğrulanmış adımlar, yanılgı kayıtları) deterministik türetilir; LLM yoktur.
İpuçları doğru cevabı açık etmez (test edilir).
"""
from __future__ import annotations

import re
from typing import Any

from ..misconception import REGISTRY
from ..model import Item, Solution, Step

STRATEGY_TR = {
    "cebirsel": "Standart yol", "yerine_koyma": "Yerine koyarak kontrol", "gorsel_temsil": "Görsel model",
    "tahmin_kontrol": "Tahmin ve kontrol", "sayi_dogrusu": "Sayı doğrusu", "carpanlara_ayirma": "Çarpanlara ayırma",
    "once_carp_sonra_bol": "Önce çarp, sonra böl", "basamak_ayristirma": "Basamaklara ayırma",
    "kenar_kenar_toplama": "Kenar kenar toplama", "parcalama": "Parçalara ayırma",
    "degisme_ozelligi": "Değişme özelliği", "kat_bulma": "Katını bulma", "gorsel_model": "Görsel model",
    "capraz_sadelestirme": "Çapraz sadeleştirme", "payda_esitleme": "Payda eşitleme",
    "kesir_carpimi": "Kesir olarak çarpma", "asamali_sadelestirme": "Aşamalı sadeleştirme",
    "kesir_kisayolu": "Kesir kısayolu", "once_yarim": "Önce yarısını al", "taban_deger": "Taban değer",
    "ekok": "EKOK ile", "capraz_carpim": "Çapraz çarpım kuralı", "once_bol": "Önce böl", "ardisik_carpim": "Ardışık çarpım",
    "once_zam_tutari": "Önce zam tutarı", "oranti_kurma": "Orantı kurma", "carpim_sabit": "Çarpım sabit",
    "once_sabitler": "Önce sabitler", "once_benzer_terimler": "Önce benzer terimler", "cap_ile": "Çap ile",
    "farkli_gruplama": "Farklı gruplama", "sirali_cikarma": "Sıralı çıkarma",
    "genel_terim_formulu": "Genel terim formülü", "acik_carpim": "Açık çarpım", "pisagor_uclusu": "Pisagor üçlüsü",
    "tumleyen_olay": "Tümleyen olay", "ters_sira_kontrol": "Ters sırayla kontrol",
    "ozdeslik_acilimi": "Özdeşlik açılımı", "farkli_taban": "Farklı taban", "deneme_kontrol": "Deneyerek kontrol",
    "parca_modeli": "Parça modeli", "hiz_zaman_grafigi": "Hız-zaman grafiği", "indirim_tutarlari": "İndirim tutarları",
    "ekok_birim_is": "EKOK ile birim iş", "kesir_olarak_pay": "Kesir olarak pay",
}


def pretty(e: str) -> str:
    """Okunur matematik: 2+5*4-4 → 2 + 5 × 4 − 4 (işaret olarak eksi bitişik kalır)."""
    out = e.replace("^(1/2)", "^½").replace("*", " × ").replace("=", " = ")
    out = re.sub(r"(?<=[\d)x½])\s*([+-])\s*", lambda m: f" {'−' if m.group(1) == '-' else '+'} ", out)
    out = re.sub(r"(\d) × x", r"\1x", " ".join(out.split()))
    return out


def _label(strategy: str) -> str:
    return STRATEGY_TR.get(strategy, strategy.replace("_", " ").capitalize())


def _core_steps(sol: Solution) -> list[Step]:
    return [s for s in sol.steps if not s.uses_context]


def _reveals(item: Item, expr: str) -> bool:
    """İfade cevabı doğrudan gösteriyor mu (ör. '12', 'x=12', şık metni)?"""
    a = item.correct.text
    v = f"{item.correct.value.numerator}" if item.correct.value.denominator == 1 else \
        f"{item.correct.value.numerator}/{item.correct.value.denominator}"
    e = re.sub(r"(?<![\d/])1×?x", "x", expr.replace(" ", "").replace("*", "×"))     # 1·x = 7 de cevaptır
    return e in (a, v, f"x={v}", f"x={a}")


_NUM = re.compile(r"\d+(?:[,/]\d+)?")


def _leaks(item: Item, text: str) -> bool:
    """Metin, kökte geçmeyen doğru cevap sayısını içeriyor mu (rastlantısal ara sonuç dahil)?"""
    ans = item.correct.text
    return ans not in set(_NUM.findall(item.stem)) and ans in set(_NUM.findall(text))


def hint_ladder(item: Item) -> list[str]:
    """En fazla 3 kademeli ipucu: yön → ilk adım → son adımdan önceki durum. Hiçbiri cevabı söylemez."""
    main = item.solutions[0]
    ctx = [s for s in main.steps if s.uses_context]
    steps = _core_steps(main)
    out: list[str] = []
    first = ctx[0].text if ctx else steps[0].text
    out.append(f"Ne isteniyor? {first}." if ctx else f"Nereden başlamalı? {first}.")
    if len(steps) >= 2 and not _reveals(item, steps[0].after):
        full = f"İlk adım: {steps[0].text}: {pretty(steps[0].before)} → {pretty(steps[0].after)}"
        out.append(full if not _leaks(item, full) else f"İlk adım: {steps[0].text}.")
    last = steps[-1]
    if len(steps) > 2 and not _reveals(item, pretty(last.before)) and not _leaks(item, pretty(last.before)):
        out.append(f"Neredeyse bitti: {pretty(last.before)}. Son adım: {last.text}.")
    elif len(steps) >= 2:
        out.append(f"Son adım: {last.text}. Sonucu şıklarla karşılaştır.")
    else:
        out.append(f"Şimdi: {last.text}. Sonucu şıklarla karşılaştır.")
    return [h for h in dict.fromkeys(out) if not _reveals(item, h) and not _leaks(item, h)]


def video_beats(item: Item) -> dict[str, Any]:
    """Sorunun kendi video çözümü (oynatıcı sahneleri): her doğrulanmış adım bir sahne."""
    main = item.solutions[0]
    beats: list[dict[str, Any]] = [{"narration": item.stem}]
    for st in main.steps:
        beats.append({"narration": st.text + ".", "equation": st.after if not st.uses_context else st.before})
    beats.append({"narration": f"Doğru cevap {item.correct.text}."})
    if len(item.solutions) > 1:
        alt = item.solutions[1]
        beats.append({"narration": f"Başka bir yol: {_label(alt.strategy)}.", "equation": _core_steps(alt)[0].before})
        for st in _core_steps(alt):
            beats.append({"narration": st.text + ".", "equation": st.after})
    return {"node_id": item.node_id, "title": "Video çözüm", "beats": beats}


def explain(item: Item, chosen: int | None = None) -> dict[str, Any]:
    """Cevaptan sonra gösterilen tam çözüm paketi."""
    options: list[dict[str, Any]] = []
    for i, o in enumerate(item.options):
        if o.misconception is None:
            why = "Doğru cevap."
        else:
            m = REGISTRY.get(o.misconception)
            why = (f"{m.description}. Bu hata {o.text} sonucunu verir." if m else "Hatalı bir yoldan elde edilir.")
        options.append({"metin": o.text, "dogru": o.misconception is None, "secilen": i == chosen, "neden": why,
                        "yanilgi": o.misconception})
    return {
        "dogru_index": item.answer_index, "dogru_metin": item.correct.text, "zorluk": item.difficulty,
        "cozumler": [{"strateji": s.strategy, "ad": _label(s.strategy), "adimlar": [
            {"metin": st.text, "once": pretty(st.before), "sonra": pretty(st.after), "baglam": st.uses_context}
            for st in s.steps]} for s in item.solutions],
        "siklar": options,
        "video": video_beats(item),
    }
