import { useEffect, useRef } from "react";
import type { Question } from "./api";

const LETTERS = ["A", "B", "C", "D", "E", "F"];

/** Soru kartı: şık seçimi fare, dokunma veya klavyeyle (1-6 / A-F). Cevap süresi kart açıldığından ölçülür. */
export function QuestionCard({ q, onAnswer, locked, chosen, verdict }: {
  q: Question;
  onAnswer: (index: number, durationMs: number) => void;
  locked: boolean;
  chosen: number | null;
  verdict?: boolean | null;   // seçilen şık doğru mu (sunucu doğru şıkkı açıklamaz)
}) {
  const shownAt = useRef(performance.now());
  useEffect(() => { shownAt.current = performance.now(); }, [q.item_id]);

  useEffect(() => {
    if (locked) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      const k = e.key.toUpperCase();
      const i = /^[1-6]$/.test(k) ? Number(k) - 1 : LETTERS.indexOf(k);
      if (i >= 0 && i < q.options.length) {
        e.preventDefault();
        onAnswer(i, Math.round(performance.now() - shownAt.current));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [locked, q, onAnswer]);

  return (
    <section className="card question" aria-labelledby={`q-${q.item_id}`}>
      {q.kaynak === "odev" && <span className="badge">Öğretmen ödevi</span>}
      <h2 id={`q-${q.item_id}`} className="stem">{q.stem}</h2>
      <div role="group" aria-label="Şıklar" className="options">
        {q.options.map((o, i) => {
          const state = chosen === i ? (verdict == null ? "chosen" : verdict ? "right" : "wrong") : "";
          return (
            <button
              key={i}
              type="button"
              className={`option ${state}`}
              disabled={locked}
              aria-pressed={chosen === i}
              onClick={() => onAnswer(i, Math.round(performance.now() - shownAt.current))}
            >
              <span className="letter" aria-hidden="true">{LETTERS[i]}</span>
              <span>{o}</span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
