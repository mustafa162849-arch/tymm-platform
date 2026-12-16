"""Feynman 'Şimdi bunu bana öğret' oturumu: meraklı küçük arkadaş rolü, en çok 3 anlatım turu."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from .evaluate import Assessment, Example, FeynmanEvaluator, Gap
from .rubric import RUBRICS

if TYPE_CHECKING:
    from ..store.base import Mastery

MAX_STUDENT_TURNS = 3
BONUS_MIN_P = 0.6        # ustalığı henüz kurulmamış düğümde 'öğretti' bonusu verilmez (oyunlaştırmaya karşı)
BONUS_RATE = 0.15        # p += (1 - p) * oran
Status = Literal["acik", "tamamlandi", "terk"]
Role = Literal["ogrenci", "yz"]


class SessionClosed(RuntimeError):
    pass


@dataclass
class Turn:
    role: Role
    text: str
    at: datetime


@dataclass
class FeynmanSession:
    id: str
    learner_id: str
    node_id: str
    status: Status
    turns: list[Turn]
    started_at: datetime
    assessment: Assessment | None = None
    mastery_bonus: float = 0.0
    active_ms: int = 0
    completed_at: datetime | None = None
    reasons: list[str] = field(default_factory=list)

    @property
    def student_turns(self) -> int:
        return sum(t.role == "ogrenci" for t in self.turns)


def opening(node_id: str) -> str:
    r = RUBRICS[node_id]
    return (f"Merhaba! Ben senden iki yaş küçüğüm ve '{r.concept}' konusunu hiç anlamadım. "
            "Bana kendi cümlelerinle, bir de sayılarla örnek vererek anlatır mısın?")


def respond(s: FeynmanSession, text: str, duration_ms: int, at: datetime, evaluator: FeynmanEvaluator,
            mastery: Mastery) -> None:
    """Öğrenci turunu ekler, birikmiş anlatımı değerlendirir, yz yanıtını ve gerekirse sonucu yazar."""
    if s.status != "acik":
        raise SessionClosed(s.id)
    s.turns.append(Turn("ogrenci", text, at))
    s.active_ms += duration_ms
    explanation = " ".join(t.text for t in s.turns if t.role == "ogrenci")
    a = evaluator.evaluate(s.node_id, explanation)
    s.assessment = a
    if not a.passed and s.student_turns < MAX_STUDENT_TURNS:
        ask = " ".join(a.questions) if a.questions else "Biraz daha açar mısın?"
        s.turns.append(Turn("yz", f"Hmm, anladığım kadarıyla... {ask}", at))
        return
    s.status, s.completed_at = "tamamlandi", at
    if a.passed:
        if mastery.p >= BONUS_MIN_P:
            s.mastery_bonus = round((1 - mastery.p) * BONUS_RATE, 6)
            mastery.p = min(1.0, mastery.p + s.mastery_bonus)
            s.reasons.append("başarılı anlatım: ustalığa 'öğretti' ağırlığı eklendi")
        else:
            s.reasons.append(f"anlatım başarılı ama ustalık {mastery.p:.2f} < {BONUS_MIN_P}: önce sorularla pekiştir")
        s.turns.append(Turn("yz", "Şimdi anladım, teşekkürler! Bunu bir öğretim kartı olarak saklıyorum.", at))
    else:
        s.reasons.append("3 turda eşik geçilmedi; boşluklar hata defterine yön verir")
        s.turns.append(Turn("yz", "Çok yardımcı oldun! Birkaç noktayı birlikte tekrar edelim, sonra yine anlatırsın.",
                            at))


# ---------- JSON (PostgreSQL jsonb) ----------
def assessment_to_json(a: Assessment | None) -> dict[str, Any] | None:
    return None if a is None else asdict(a)


def assessment_from_json(d: dict[str, Any] | None) -> Assessment | None:
    if d is None:
        return None
    return Assessment(d["node_id"], d["scores"], d["total"], d["passed"], [Gap(**g) for g in d["gaps"]],
                      [Example(**e) for e in d["examples"]], list(d["questions"]))


def turns_to_json(turns: list[Turn]) -> list[dict[str, str]]:
    return [{"role": t.role, "text": t.text, "at": t.at.isoformat()} for t in turns]


def turns_from_json(d: list[dict[str, str]]) -> list[Turn]:
    return [Turn(t["role"], t["text"], datetime.fromisoformat(t["at"])) for t in d]  # type: ignore[arg-type]
