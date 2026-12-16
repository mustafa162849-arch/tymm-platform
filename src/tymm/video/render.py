"""Görüntü üreticiler. Manim (hareketli) varsa o; yoksa ffmpeg ile statik slayt (her zaman çalışır)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Protocol

from .script import LessonScript

W, H, FPS = 1280, 720, 25
FONT_CANDIDATES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                   "C:/Windows/Fonts/arial.ttf")


class RenderError(RuntimeError):
    pass


class Renderer(Protocol):
    name: str

    def render(self, script: LessonScript, durations: list[float], out_mp4: Path, workdir: Path) -> None:
        """Sessiz video üretir: sahne i, durations[i] saniye sürer."""
        ...


def manim_source(script: LessonScript, durations: list[float]) -> str:
    """Manim sahne kaynağı. Metin/denklem repr ile gömülür (kod enjeksiyonu yok); LaTeX gerekmez (Text)."""
    beats = [(b.narration, b.equation, d) for b, d in zip(script.beats, durations, strict=True)]
    return f'''from manim import *

TITLE = {script.title!r}
BEATS = {beats!r}


class LessonScene(Scene):
    def construct(self):
        self.camera.background_color = "#14213d"
        title = Text(TITLE, font_size=34, color=YELLOW).to_edge(UP)
        self.add(title)
        for narration, equation, seconds in BEATS:
            used = 0.0
            group = VGroup()
            if equation:
                eq = Text(equation, font="DejaVu Sans Mono", font_size=56)
                group.add(eq)
            cap = Text(narration, font_size=26, line_spacing=0.9).scale_to_fit_width(12).to_edge(DOWN)
            if equation:
                self.play(Write(eq), FadeIn(cap), run_time=min(1.2, seconds / 2))
                used = min(1.2, seconds / 2)
            else:
                self.play(FadeIn(cap), run_time=min(0.6, seconds / 2))
                used = min(0.6, seconds / 2)
            self.wait(max(0.0, seconds - used - 0.3))
            self.play(FadeOut(group), FadeOut(cap), run_time=0.3)
'''


class ManimRenderer:
    name = "manim"

    @staticmethod
    def available() -> bool:
        return shutil.which("manim") is not None

    def render(self, script: LessonScript, durations: list[float], out_mp4: Path, workdir: Path) -> None:
        src = workdir / "manim_scene.py"
        src.write_text(manim_source(script, durations), encoding="utf-8")
        media = workdir / "media"
        r = subprocess.run(["manim", "render", "-qm", "--fps", str(FPS), "--media_dir", str(media),
                            "-o", "scene.mp4", str(src), "LessonScene"], capture_output=True, timeout=1800, check=False)
        found = next(media.rglob("scene.mp4"), None)
        if r.returncode != 0 or found is None:
            raise RenderError(f"manim başarısız: {r.stderr.decode(errors='replace')[-400:]}")
        shutil.copyfile(found, out_mp4)


class FfmpegSlideRenderer:
    """Statik slaytlar (başlık + denklem + altyazı metni). Manim kurulu olmayan ortamlar için güvenilir yedek."""

    name = "ffmpeg-slayt"

    @staticmethod
    def available() -> bool:
        return shutil.which("ffmpeg") is not None

    @staticmethod
    def _font() -> str:
        for f in FONT_CANDIDATES:
            if Path(f).exists():
                return f
        raise RenderError("yazı tipi bulunamadı (DejaVu Sans / Liberation Sans kurun)")

    def render(self, script: LessonScript, durations: list[float], out_mp4: Path, workdir: Path) -> None:
        font = self._font()
        parts: list[Path] = []
        for i, (b, secs) in enumerate(zip(script.beats, durations, strict=True)):
            texts = {"t": script.title, "e": b.equation or "", "n": _wrap(b.narration)}
            files = {}
            for k, v in texts.items():
                p = workdir / f"b{i}_{k}.txt"
                p.write_text(v, encoding="utf-8")
                files[k] = p.as_posix().replace(":", r"\:")
            vf = (f"drawtext=fontfile={font}:textfile={files['t']}:fontcolor=0xffd60a:fontsize=36:x=(w-text_w)/2:y=40,"
                  f"drawtext=fontfile={font}:textfile={files['e']}:fontcolor=white:fontsize=64:x=(w-text_w)/2:y=(h-text_h)/2-30,"
                  f"drawtext=fontfile={font}:textfile={files['n']}:fontcolor=0xe5e5e5:fontsize=28:x=(w-text_w)/2:y=h-170:line_spacing=8")
            out = workdir / f"b{i}.mp4"
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x14213d:s={W}x{H}:r={FPS}:d={secs:.3f}",
                   "-vf", vf, "-pix_fmt", "yuv420p", "-c:v", "libx264", str(out)]
            _run(cmd)
            parts.append(out)
        lst = workdir / "parts.txt"
        lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out_mp4)])


def _wrap(text: str, width: int = 62) -> str:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return "\n".join([*lines, cur] if cur else lines)


def _run(cmd: list[str]) -> None:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=900, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RenderError(f"{cmd[0]} çalıştırılamadı: {e}") from e
    if r.returncode != 0:
        raise RenderError(f"{cmd[0]} başarısız: {r.stderr.decode(errors='replace')[-400:]}")


def default_renderer(prefer: str | None = None) -> Renderer:
    if prefer == "ffmpeg" or (prefer is None and not ManimRenderer.available()):
        if not FfmpegSlideRenderer.available():
            raise RenderError("ne manim ne ffmpeg kurulu")
        return FfmpegSlideRenderer()
    if prefer == "manim" and not ManimRenderer.available():
        raise RenderError("manim kurulu değil (pip install manim)")
    return ManimRenderer()


__all__ = ["FfmpegSlideRenderer", "ManimRenderer", "RenderError", "Renderer", "default_renderer", "manim_source"]
