"""Veli ve öğretmen panelleri: saf hesaplar (depo ve HTTP'den bağımsız).

İlkeler (rakip analizi, tasarım belgesi bölüm 5):
- Veliye ham puan/sıralama değil, eyleme dönük kart gösterilir. Her kartın bir "ne yapabilirim" eylemi vardır.
- Etiketler damgalamaz: "yetersiz", "başarısız", "zayıf" yok; başka çocuklarla karşılaştırma yok.
- "Etkin süre" ekranda açık kalma süresi değildir: her olayın süresi üst sınırla kırpılır (ekranı açık bırakıp
  gitmek süreyi şişirmez).
- Öğretmen ısı haritası ustalık ve unutma riskini birlikte gösterir; ödev tek tıkla eşiğin altındakilere gider.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo

from .graph import CurriculumGraph
from .learner import srs
from .misconception import REGISTRY
from .store.base import Activity, Assignment, Learner, Mastery

MASTERY_THRESHOLD = 0.8
RISK_RETENTION = 0.7            # ustalık kurulmuş ama hatırlama olasılığı bunun altına inmiş: unutma riski
CHANGE_EPS = 0.05               # haftalık değişimde gürültü eşiği
TRT = timezone(timedelta(hours=3), "TRT")   # Türkiye 2016'dan beri sabit UTC+3 (yaz saati yok)

# Etkin süre üst sınırları (ms): bir soru en fazla 5 dk, Feynman oturumu 20 dk, SOS 30 dk sayılır.
CAP_MS = {"calisma": 5 * 60_000, "tani": 5 * 60_000, "feynman": 20 * 60_000, "sos": 30 * 60_000, "deneme": 5 * 60_000}
MIN_GRADED_FOR_HOUR = 8         # verimli saat önerisi için en az cevap
MIN_PER_BUCKET = 4

LABELS = {
    "baslamadi": "Henüz başlamadı",
    "kuruluyor": "Öğreniyor",
    "ustalik": "Ustalaştı",
    "unutma_riski": "Tekrar zamanı",
}
FORBIDDEN_WORDS = ("yetersiz", "başarısız", "zayıf", "tembel", "sıralama")


def mastery_label(m: Mastery | None, now: datetime) -> str:
    if m is None:
        return "baslamadi"
    if m.p >= MASTERY_THRESHOLD:
        if m.last is not None:
            days = (now - m.last).total_seconds() / 86400
            if srs.retention(days, m.stability) < RISK_RETENTION:
                return "unutma_riski"
        return "ustalik"
    return "kuruluyor"


def effective_ms(acts: Iterable[Activity]) -> int:
    return sum(min(max(a.duration_ms, 0), CAP_MS.get(a.kind, 5 * 60_000)) for a in acts)


def _minutes(ms: int) -> int:
    return round(ms / 60_000)


def productive_window(acts: Sequence[Activity], tz: tzinfo = TRT) -> str | None:
    """En yüksek doğruluklu iki saatlik dilim (yerel saat). Yeterli veri yoksa None: tahmin uydurulmaz."""
    graded = [a for a in acts if a.correct is not None]
    if len(graded) < MIN_GRADED_FOR_HOUR:
        return None
    buckets: dict[int, list[bool]] = defaultdict(list)
    for a in graded:
        buckets[a.at.astimezone(tz).hour // 2].append(bool(a.correct))
    ok = [(sum(v) / len(v), len(v), b) for b, v in buckets.items() if len(v) >= MIN_PER_BUCKET]
    if not ok:
        return None
    _, _, b = max(ok)
    return f"{2 * b:02d}:00-{(2 * b + 2) % 24:02d}:00"


@dataclass(frozen=True)
class TopicRow:
    node_id: str
    name: str
    status: str
    p: float | None
    change: float | None        # None: geçen hafta kaydı yoktu


def _topics(l: Learner, prev: dict[str, float], graph: CurriculumGraph, now: datetime) -> list[TopicRow]:
    rows = []
    for n in graph.topological_order(set(l.mastery) & set(graph.nodes)):
        m = l.mastery[n]
        before = prev.get(n)
        rows.append(TopicRow(n, graph.nodes[n].name, mastery_label(m, now), round(m.p, 3),
                             None if before is None else round(m.p - before, 3)))
    return rows


def weekly_report(l: Learner, week: Sequence[Activity], prev_week: Sequence[Activity], prev_mastery: dict[str, float],
                  graph: CurriculumGraph, now: datetime, tz: tzinfo = TRT) -> dict[str, object]:
    days = sorted({a.at.astimezone(tz).date() for a in week})
    minutes, prev_minutes = _minutes(effective_ms(week)), _minutes(effective_ms(prev_week))
    graded = [a for a in week if a.correct is not None]
    topics = _topics(l, prev_mastery, graph, now)
    improved = [t for t in topics if (t.change is None and t.p is not None and t.p >= 0.5)
                or (t.change is not None and t.change >= CHANGE_EPS)]
    risks = [t for t in topics if t.status == "unutma_riski"]
    open_mis = Counter(e.misconception for e in l.errors if not e.closed and e.misconception)
    window = productive_window(week, tz)

    if not week:
        summary = "Bu hafta çalışma kaydı yok. 10 dakikalık kısa bir tekrarla yeniden başlamak kolaydır."
    else:
        parts = [f"Bu hafta {len(days)} gün, toplam {minutes} dakika çalıştı."]
        if improved:
            parts.append(f"{len(improved)} konuda ilerledi.")
        if risks:
            parts.append(f"Tekrar zamanı gelen {len(risks)} konu var.")
        summary = " ".join(parts)

    cards: list[dict[str, str]] = []
    for t in risks[:2]:
        cards.append({"tur": "tekrar", "baslik": f"Tekrar zamanı: {t.name}",
                      "metin": "Bu konuyu biliyor ama bir süredir tekrar etmedi; unutma eğrisi düşüşte.",
                      "eylem": "Bugün 5 dakikalık tekrar görevini birlikte açın."})
    if improved:
        names = ", ".join(t.name for t in improved[:3])
        cards.append({"tur": "takdir", "baslik": "İlerleme var",
                      "metin": f"Şu konularda ilerledi: {names}.",
                      "eylem": "Sonucu değil emeği övün: 'Bunu nasıl çözdüğünü anlatır mısın?'"})
    if open_mis:
        code, n = open_mis.most_common(1)[0]
        desc = REGISTRY[code].description if code in REGISTRY else code
        cards.append({"tur": "hata_defteri", "baslik": f"Hata defterinde {sum(open_mis.values())} açık yanılgı",
                      "metin": f"En sık: {desc} ({n} kez).",
                      "eylem": "Ondan bu soruyu size öğretmesini isteyin; anlatırken kendisi fark eder."})
    if week and len(days) < 3:
        cards.append({"tur": "duzen", "baslik": "Düzen kurmak",
                      "metin": f"Bu hafta {len(days)} gün çalıştı. Kısa ama sık çalışma, uzun ve seyrek çalışmadan "
                               "daha kalıcıdır.",
                      "eylem": "Haftada 3 gün, 20 dakikalık bir hedefi birlikte belirleyin."})
    if not week:
        cards.append({"tur": "baslangic", "baslik": "Yeniden başlama",
                      "metin": "Uzun aradan sonra ilk adım en zorudur; görev kısa tutuldu.",
                      "eylem": "Bugünkü plandaki ilk 10 dakikalık görevi birlikte başlatın."})
    if window:
        cards.append({"tur": "verimli_saat", "baslik": f"Verimli saat: {window}",
                      "metin": "Bu saatlerde cevapları daha isabetli.",
                      "eylem": "Ödev ve tekrarları bu saat aralığına planlayın."})

    return {
        "ogrenci": {"id": l.id, "ad": l.name, "sinif": l.grade},
        "donem": {"baslangic": (now - timedelta(days=7)).isoformat(), "bitis": now.isoformat()},
        "ozet": summary,
        "calisma": {"gun": len(days), "gunler": [d.isoformat() for d in days], "etkin_dk": minutes,
                    "gecen_hafta_dk": prev_minutes, "degisim_dk": minutes - prev_minutes,
                    "soru": len(graded), "dogru": sum(1 for a in graded if a.correct),
                    "feynman": sum(1 for a in week if a.kind == "feynman"),
                    "sos": sum(1 for a in week if a.kind == "sos")},
        "konular": [{"dugum": t.node_id, "ad": t.name, "durum": t.status, "etiket": LABELS[t.status],
                     "p": t.p, "haftalik_degisim": t.change} for t in topics],
        "verimli_saat": window,
        "kartlar": cards,
    }


# ---------------- öğretmen ----------------
def heatmap(members: Sequence[Learner], graph: CurriculumGraph, now: datetime,
            nodes: Sequence[str] | None = None) -> dict[str, object]:
    cols = list(nodes) if nodes else graph.topological_order(
        {n for l in members for n in l.mastery} & set(graph.nodes))
    rows, col_stats = [], {n: Counter[str]() for n in cols}
    p_sum: dict[str, list[float]] = {n: [] for n in cols}
    for l in sorted(members, key=lambda x: (x.name.casefold(), x.id)):     # ad sırası: başarı sıralaması yok
        cells = {}
        for n in cols:
            m = l.mastery.get(n)
            status = mastery_label(m, now)
            col_stats[n][status] += 1
            if m is not None:
                p_sum[n].append(m.p)
            cells[n] = {"p": round(m.p, 3) if m else None, "durum": status}
        rows.append({"ogrenci_id": l.id, "ad": l.name, "hucreler": cells})
    return {
        "sutunlar": [{"dugum": n, "ad": graph.nodes[n].name,
                      "dagilim": {k: col_stats[n].get(k, 0) for k in LABELS},
                      "ortalama_p": round(sum(p_sum[n]) / len(p_sum[n]), 3) if p_sum[n] else None} for n in cols],
        "satirlar": rows,
    }


def class_misconceptions(members: Sequence[Learner], top: int = 3) -> list[dict[str, object]]:
    by_code: dict[str, set[str]] = defaultdict(set)
    total: Counter[str] = Counter()
    node_of: dict[str, str] = {}
    for l in members:
        for e in l.errors:
            if e.closed or not e.misconception:
                continue
            by_code[e.misconception].add(l.id)
            total[e.misconception] += 1
            node_of.setdefault(e.misconception, e.node_id)
    ranked = sorted(by_code, key=lambda c: (-len(by_code[c]), -total[c], c))[:top]
    out = []
    for c in ranked:
        desc = REGISTRY[c].description if c in REGISTRY else c
        out.append({"yanilgi": c, "aciklama": desc, "dugum": node_of[c], "ogrenci": len(by_code[c]),
                    "toplam": total[c],
                    "oneri": f"Yarın derse 5 dakikalık ısınma: '{desc}' yanılgısını tahtada bir karşı örnekle "
                             f"tartışın ({len(by_code[c])} öğrencide görüldü)."})
    return out


def assignment_targets(members: Sequence[Learner], node_id: str) -> list[str]:
    return sorted(l.id for l in members if l.mastery.get(node_id, Mastery(p=0.0)).p < MASTERY_THRESHOLD)


def assignment_progress(a: Assignment, acts: Sequence[Activity], today: date) -> dict[str, object]:
    items = set(a.item_ids)
    seen = {x.item_id for x in acts if x.item_id in items and x.at > a.created_at}
    right = {x.item_id for x in acts if x.item_id in items and x.at > a.created_at and x.correct}
    if len(seen) == len(items):
        status = "tamamlandi"
    elif today > a.due:
        status = "gecikti"
    elif seen:
        status = "devam"
    else:
        status = "baslamadi"
    return {"cozulen": len(seen), "dogru": len(right), "toplam": len(items), "durum": status}
