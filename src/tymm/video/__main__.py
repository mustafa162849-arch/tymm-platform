"""Kullanım: python -m tymm.video build senaryo.json --out cikti/ [--renderer ffmpeg|manim]
Ortam: TYMM_TTS_CMD (ör. "espeak-ng -v tr -f {text_file} -w {out}"); yoksa sessiz ses üretilir."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ..seed import seed_graph
from .build import build_video
from .render import RenderError, default_renderer
from .script import ScriptError, parse_script
from .tts import TTSError, tts_from_env


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tymm.video")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("script")
    b.add_argument("--out", default="video-cikti")
    b.add_argument("--renderer", choices=["ffmpeg", "manim"])
    b.add_argument("--check-only", action="store_true", help="yalnız senaryoyu ve matematiği doğrula")
    a = p.parse_args(argv)
    try:
        data = json.loads(Path(a.script).read_text(encoding="utf-8"))
        script = parse_script(data, seed_graph())
    except (OSError, json.JSONDecodeError) as e:
        print("HATA: senaryo okunamadı:", e)
        return 1
    except ScriptError as e:
        for line in e.errors:
            print("HATA:", line)
        return 1
    print(f"senaryo geçerli: {len(script.beats)} sahne, denklemler denk")
    if a.check_only:
        return 0
    try:
        r = build_video(script, Path(a.out), tts=tts_from_env(), renderer=default_renderer(a.renderer))
    except (RenderError, TTSError) as e:
        print("HATA:", e)
        return 1
    print(f"hazır: {r.mp4} ({r.seconds:.0f} sn, {r.renderer}); altyazı: {r.vtt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
