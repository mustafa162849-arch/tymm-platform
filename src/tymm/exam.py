"""Süreli deneme sınavı ve konu testi.

Biçimler (öğrenci seçer, sunucu kurar):
- LGS matematik denemesi: 20 soru, 40 dakika (LGS sayısal oturumu: 20 matematik + 20 fen, 80 dk; tek ders
  için orantılı süre). Kapsam 8. sınıf kavramları; zorluk karışımı 4 temel, 8 orta, 8 ileri/yeni nesil.
- Konu testi: seçilen 1-5 kavramdan 5-20 soru, soru başına 90 saniye (süresiz de seçilebilir).
- Yanlışlarını tekrar çöz: tamamlanmış bir sınavın yanlış ve boş soruları, aynı süre kuralıyla.

Kurallar: soru kitapçığı gibi ileri-geri gezilir, cevap değiştirilir, soru işaretlenir; her değişiklik sunucuya
anında yazılır (sayfa yenilense de kaldığı yerden sürer). Süre sunucu saatine göre tutulur; süre dolunca cevap
kabul edilmez ve sınav kendiliğinden teslim edilir. Net = doğru − yanlış / 3 (LGS kuralı: 3 yanlış 1 doğruyu
götürür). Bitişte cevaplanan her soru ustalığa ve tekrar takvimine işlenir, yanlışlar hata defterine yazılır.
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from .graph import CurriculumGraph
from .model import Item

ExamKind = Literal["lgs", "konu", "yanlis"]
ExamStatus = Literal["devam", "tamamlandi", "iptal"]
FinishReason = Literal["teslim", "sure"]

LGS_QUESTIONS, LGS_MINUTES, LGS_GRADE = 20, 40, 8
LGS_MIX = (("temel", 4), ("orta", 8), ("ileri", 8))
TOPIC_MIN, TOPIC_MAX, TOPIC_MAX_NODES = 5, 20, 5
PER_QUESTION_MS = 90_000
GRACE_MS = 5_000                 # ağ gecikmesi payı: son saniyede gönderilen cevap kabul edilir
MIN_QUESTIONS = 5
WEAK_RATIO = 0.7                 # kavram neti / soru sayısı bunun altındaysa zayıf
MAX_QUESTION_MS = 30 * 60_000
WRONG_PENALTY = 3


class ExamError(ValueError):
    """Sınav kurulamadı (yetersiz soru, geçersiz seçim)."""


class ExamClosed(RuntimeError):
    pass


@dataclass
class ExamQuestion:
    item_id: str
    node_id: str
    chosen: int | None = None
    flagged: bool = False
    ms: int = 0


@dataclass
class ExamSession:
    id: str
    learner_id: str
    kind: ExamKind
    title: str
    status: ExamStatus
    started_at: datetime
    duration_ms: int | None                     # None: süresiz
    questions: list[ExamQuestion]
    source_exam: str | None = None
    completed_at: datetime | None = None
    finish_reason: FinishReason | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def deadline(self) -> datetime | None:
        return None if self.duration_ms is None else self.started_at + timedelta(milliseconds=self.duration_ms)

    def remaining_ms(self, now: datetime) -> int | None:
        d = self.deadline
        if d is None:
            return None
        return max(0, int((d - now).total_seconds() * 1000))


# ---------------- kurulum ----------------
def _level(it: Item) -> str:
    return "ileri" if it.difficulty == "ileri" or it.context_mode == "functional" else it.difficulty


def _pick(cands: list[Item], used: set[str], seen: Counter[str], want: str | None, rng: random.Random) -> Item | None:
    pool = [i for i in cands if i.id not in used]
    if not pool:
        return None
    rng.shuffle(pool)       # eşitlikte rastgele: her denemede aynı sorular gelmesin
    return min(pool, key=lambda i: (seen[i.id], 0 if want is None or _level(i) == want else 1))


def _ordered(items: list[Item]) -> list[Item]:
    rank = {"temel": 0, "orta": 1, "ileri": 2}
    return sorted(items, key=lambda i: rank.get(_level(i), 1))   # kitapçık: kolaydan zora (sıralama kararlı)


def build_lgs(published: list[Item], graph: CurriculumGraph, seen: Counter[str], rng: random.Random) -> list[Item]:
    nodes = sorted(n for n, v in graph.nodes.items() if v.grade == LGS_GRADE)
    by_node: dict[str, list[Item]] = defaultdict(list)
    for it in published:
        if it.node_id in nodes:
            by_node[it.node_id].append(it)
    nodes = [n for n in nodes if by_node[n]]
    if not nodes:
        raise ExamError("LGS denemesi için 8. sınıf sorusu yok")
    rng.shuffle(nodes)
    wants = [lvl for lvl, k in LGS_MIX for _ in range(k)]
    used: set[str] = set()
    out: list[Item] = []
    per_node: Counter[str] = Counter()
    for k, want in enumerate(wants):
        # konu dengesi: en az soru verilen kavramdan başla (dönüşümlü), uygun zorluk yoksa en yakını
        order = sorted(nodes, key=lambda n: (per_node[n], (nodes.index(n) - k) % len(nodes)))
        for n in order:
            got = _pick(by_node[n], used, seen, want, rng)
            if got is not None:
                out.append(got)
                used.add(got.id)
                per_node[n] += 1
                break
    if len(out) < MIN_QUESTIONS:
        raise ExamError("LGS denemesi için yeterli soru yok")
    return _ordered(out)


def build_topic(published: list[Item], node_ids: list[str], count: int, seen: Counter[str],
                rng: random.Random) -> list[Item]:
    if not 1 <= len(node_ids) <= TOPIC_MAX_NODES or len(set(node_ids)) != len(node_ids):
        raise ExamError(f"1-{TOPIC_MAX_NODES} farklı konu seçilmeli")
    if not TOPIC_MIN <= count <= TOPIC_MAX:
        raise ExamError(f"soru sayısı {TOPIC_MIN}-{TOPIC_MAX} olmalı")
    by_node = {n: [i for i in published if i.node_id == n] for n in node_ids}
    if any(not v for v in by_node.values()):
        raise ExamError("seçilen konulardan birinde yayınlanmış soru yok")
    cycle = ["temel", "orta", "orta", "ileri"]
    used: set[str] = set()
    out: list[Item] = []
    k = 0
    while len(out) < count:
        progressed = False
        for n in node_ids:
            if len(out) >= count:
                break
            it = _pick(by_node[n], used, seen, cycle[k % len(cycle)], rng)
            k += 1
            if it is not None:
                out.append(it)
                used.add(it.id)
                progressed = True
        if not progressed:
            break
    if len(out) < MIN_QUESTIONS:
        raise ExamError("seçilen konularda yeterli soru yok")
    return _ordered(out)


def build_retry(prev: ExamSession, published: list[Item]) -> list[Item]:
    if prev.status != "tamamlandi":
        raise ExamError("tekrar için önce sınavı bitir")
    by_id = {i.id: i for i in published}
    out = [by_id[q.item_id] for q in prev.questions if q.item_id in by_id and not _is_correct(q, by_id[q.item_id])]
    if not out:
        raise ExamError("bu sınavda yanlış veya boş soru yok")
    return out


def new_session(sid: str, learner_id: str, kind: ExamKind, title: str, items: list[Item], at: datetime, *,
                timed: bool = True, source_exam: str | None = None, meta: dict[str, Any] | None = None
                ) -> ExamSession:
    if kind == "lgs":
        duration: int | None = LGS_MINUTES * 60_000
    else:
        duration = len(items) * PER_QUESTION_MS if timed else None
    return ExamSession(sid, learner_id, kind, title, "devam", at, duration,
                       [ExamQuestion(i.id, i.node_id) for i in items], source_exam, meta=dict(meta or {}))


# ---------------- çözerken ----------------
def expire_if_due(s: ExamSession, now: datetime) -> bool:
    """Süre (pay dahil) dolduysa sınavı teslim eder. Değişiklik olduysa True."""
    d = s.deadline
    if s.status == "devam" and d is not None and now > d + timedelta(milliseconds=GRACE_MS):
        finish(s, d, "sure")
        return True
    return False


def set_answer(s: ExamSession, index: int, chosen: int | None, flagged: bool | None, add_ms: int,
               n_options: int, now: datetime) -> bool:
    """Cevabı yazar. Süre dolmuşsa sınavı teslim eder ve False döner (cevap yazılmaz)."""
    if s.status != "devam":
        raise ExamClosed(s.id)
    if expire_if_due(s, now):
        return False
    if not 0 <= index < len(s.questions):
        raise IndexError(index)
    if chosen is not None and not 0 <= chosen < n_options:
        raise ExamError("şık yok")
    q = s.questions[index]
    q.chosen = chosen
    if flagged is not None:
        q.flagged = flagged
    q.ms = min(q.ms + max(0, add_ms), MAX_QUESTION_MS)
    return True


def finish(s: ExamSession, at: datetime, reason: FinishReason) -> None:
    if s.status != "devam":
        raise ExamClosed(s.id)
    s.status, s.completed_at, s.finish_reason = "tamamlandi", at, reason


def cancel(s: ExamSession, at: datetime) -> None:
    """Vazgeç: sonuç ve ustalık yazılmaz (yarım kalan süresiz testler yeni sınavı engellemesin)."""
    if s.status != "devam":
        raise ExamClosed(s.id)
    s.status, s.completed_at = "iptal", at


def graded(s: ExamSession, by_id: dict[str, Item]) -> list[tuple[ExamQuestion, Item, bool]]:
    """Cevaplanan sorular (boşlar hariç): ustalık ve hata defteri yazımı için."""
    out = []
    for q in s.questions:
        it = by_id.get(q.item_id)
        if it is not None and q.chosen is not None and q.chosen < len(it.options):
            out.append((q, it, q.chosen == it.answer_index))
    return out


def _is_correct(q: ExamQuestion, it: Item) -> bool:
    return q.chosen is not None and q.chosen == it.answer_index


def net(correct: int, wrong: int) -> float:
    return round(correct - wrong / WRONG_PENALTY, 2)


# ---------------- sonuç ----------------
@dataclass
class _Tally:
    n: int = 0
    d: int = 0
    y: int = 0
    b: int = 0
    ms: int = 0

    def add(self, q: ExamQuestion, ok: bool | None) -> None:
        self.n += 1
        self.ms += q.ms
        if ok is None:
            self.b += 1
        elif ok:
            self.d += 1
        else:
            self.y += 1

    def out(self) -> dict[str, Any]:
        return {"soru": self.n, "dogru": self.d, "yanlis": self.y, "bos": self.b, "net": net(self.d, self.y),
                "basari": round(max(0.0, net(self.d, self.y)) / self.n, 4) if self.n else 0.0,
                "ort_sure_ms": self.ms // self.n if self.n else 0}


def summary(s: ExamSession, by_id: dict[str, Item]) -> dict[str, Any]:
    t = _Tally()
    for q in s.questions:
        it = by_id.get(q.item_id)
        t.add(q, None if it is None or q.chosen is None else q.chosen == it.answer_index)
    return t.out()


def report(s: ExamSession, by_id: dict[str, Item], graph: CurriculumGraph,
           misconception_text: dict[str, str]) -> dict[str, Any]:
    """Bitmiş sınav için tam karne: genel, kavram, zorluk, yanılgı, zayıf noktalar."""
    total = _Tally()
    per_node: dict[str, _Tally] = defaultdict(_Tally)
    per_level: dict[str, _Tally] = defaultdict(_Tally)
    mis: Counter[str] = Counter()
    for q in s.questions:
        it = by_id.get(q.item_id)
        ok = None if it is None or q.chosen is None else q.chosen == it.answer_index
        total.add(q, ok)
        per_node[q.node_id].add(q, ok)
        if it is not None:
            per_level["yeni_nesil" if it.context_mode == "functional" else it.difficulty].add(q, ok)
            if ok is False and q.chosen is not None:
                code = it.options[q.chosen].misconception
                if code:
                    mis[code] += 1

    def name(n: str) -> str:
        return graph.nodes[n].name if n in graph.nodes else n

    nodes = [{"dugum": n, "ad": name(n), **t.out()} for n, t in per_node.items()]
    nodes.sort(key=lambda r: (r["basari"], -r["soru"], r["dugum"]))
    weak = [r for r in nodes if r["basari"] < WEAK_RATIO]
    return {
        **total.out(),
        "sure_ms": int(((s.completed_at or s.started_at) - s.started_at).total_seconds() * 1000),
        "konular": nodes,
        "zorluk": {k: v.out() for k, v in sorted(per_level.items())},
        "yanilgilar": [{"kod": c, "sayi": k, "metin": misconception_text.get(c)} for c, k in mis.most_common()],
        "zayif": [r["dugum"] for r in weak],
    }


# ---------------- JSON ----------------
def to_json(s: ExamSession) -> dict[str, Any]:
    return {"kind": s.kind, "title": s.title, "duration_ms": s.duration_ms, "source_exam": s.source_exam,
            "finish_reason": s.finish_reason, "meta": s.meta,
            "questions": [{"item_id": q.item_id, "node_id": q.node_id, "chosen": q.chosen, "flagged": q.flagged,
                           "ms": q.ms} for q in s.questions]}


def from_json(sid: str, learner_id: str, status: ExamStatus, started_at: datetime, completed_at: datetime | None,
              d: dict[str, Any]) -> ExamSession:
    return ExamSession(
        sid, learner_id, d["kind"], d["title"], status, started_at, d["duration_ms"],
        [ExamQuestion(q["item_id"], q["node_id"], q["chosen"], q["flagged"], q["ms"]) for q in d["questions"]],
        d.get("source_exam"), completed_at, d.get("finish_reason"), dict(d.get("meta") or {}))
