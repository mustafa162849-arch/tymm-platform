"""Bayesian Knowledge Tracing: açıklanabilir ustalık tahmini."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BKTParams:
    slip: float = 0.1      # biliyor ama yanlış yapma
    guess: float = 0.2     # bilmiyor ama doğru yapma (şık sayısına göre maddeden alınabilir)
    transit: float = 0.15  # bir denemede öğrenme geçişi
    prior: float = 0.2


def update(p_known: float, correct: bool, params: BKTParams = BKTParams()) -> float:
    if not 0.0 <= p_known <= 1.0:
        raise ValueError("p_known [0,1] dışında")
    s, g, t = params.slip, params.guess, params.transit
    if correct:
        num = p_known * (1 - s)
        den = num + (1 - p_known) * g
    else:
        num = p_known * s
        den = num + (1 - p_known) * (1 - g)
    posterior = num / den if den > 0 else p_known
    return posterior + (1 - posterior) * t
