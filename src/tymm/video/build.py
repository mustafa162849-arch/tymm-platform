"""Hattın birleştiricisi: doğrula -> seslendir -> görüntüle -> birleştir -> altyazı."""
from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .render import Renderer, RenderError, _run, default_renderer, manim_source
from .script import LessonScript
from .tts import TTS, SilentTTS

GAP = 0.35     # sahneler arası boşluk (sn)


@dataclass(frozen=True)
class BuildResult:
    mp4: Path
    vtt: Path
    seconds: float
    renderer: str


def _ts(t: float) -> str:
    ms = round(t * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def vtt(script: LessonScript, durations: list[float]) -> str:
    out, t = ["WEBVTT", ""], 0.0
    for i, (b, d) in enumerate(zip(script.beats, durations, strict=True), 1):
        out += [str(i), f"{_ts(t)} --> {_ts(t + d)}", b.narration, ""]
        t += d
    return "\n".join(out)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().translate(str.maketrans("çğıöşüı", "cgiosui"))).strip("-")[:60] or "ders"


def build_video(script: LessonScript, out_dir: Path, *, tts: TTS | None = None, renderer: Renderer | None = None) -> BuildResult:
    """Sahne süreleri sesin gerçek süresinden gelir; görüntü ve ses aynı süreyle kurulur (kayma olmaz)."""
    tts = tts or SilentTTS()
    renderer = renderer or default_renderer()
    out_dir.mkdir(parents=True, exist_ok=True)
    name = slug(script.title)
    with tempfile.TemporaryDirectory(prefix="tymm-video-") as td:
        work = Path(td)
        wavs, durations = [], []
        for i, b in enumerate(script.beats):
            w = work / f"s{i}.wav"
            secs = tts.synth(b.narration, w)
            wavs.append(w)
            durations.append(round(secs + GAP, 3))
        silent = work / "silent.mp4"
        renderer.render(script, durations, silent, work)

        # Ses: her sahnenin sesi + sahne sonu boşluğu, sırayla birleştirilir.
        padded = []
        for i, (w, d) in enumerate(zip(wavs, durations, strict=True)):
            p = work / f"p{i}.wav"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(w), "-af", "apad", "-t", f"{d:.3f}", str(p)])
            padded.append(p)
        lst = work / "audio.txt"
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in padded), encoding="utf-8")
        mp4 = out_dir / f"{name}.mp4"
        _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(silent), "-f", "concat", "-safe", "0", "-i", str(lst),
              "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(mp4)])
    vtt_path = out_dir / f"{name}.vtt"
    vtt_path.write_text(vtt(script, durations), encoding="utf-8")
    (out_dir / f"{name}.manim.py").write_text(manim_source(script, durations), encoding="utf-8")
    (out_dir / f"{name}.json").write_text(json.dumps(
        {"node_id": script.node_id, "title": script.title, "saniye": sum(durations), "gorsel": renderer.name,
         "sahneler": [{"anlatim": b.narration, "denklem": b.equation, "sure": d}
                      for b, d in zip(script.beats, durations, strict=True)]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return BuildResult(mp4, vtt_path, sum(durations), renderer.name)


__all__ = ["BuildResult", "RenderError", "build_video", "vtt"]
