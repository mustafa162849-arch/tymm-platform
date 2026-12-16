"""Seslendirme sağlayıcıları. Sağlayıcı değişse de hat aynı kalır: yalnız `synth` sözleşmesi."""
from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Protocol

WORDS_PER_SECOND = 2.4     # Türkçe anlatım hızı: yaklaşık 145 sözcük/dk
RATE = 22050


class TTSError(RuntimeError):
    pass


class TTS(Protocol):
    def synth(self, text: str, out_wav: Path) -> float:
        """Metni `out_wav` (PCM WAV) dosyasına yazar; süreyi saniye olarak döndürür."""
        ...


def estimate_seconds(text: str) -> float:
    return max(1.5, len(text.split()) / WORDS_PER_SECOND + 0.4)


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


class SilentTTS:
    """Geliştirme/CI: sessiz ses üretir; süre sözcük sayısından tahmin edilir."""

    def synth(self, text: str, out_wav: Path) -> float:
        secs = estimate_seconds(text)
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(b"\x00\x00" * int(RATE * secs))
        return secs


class CommandTTS:
    """Yerel TTS komutu (espeak-ng, piper vb.). Şablonda {text_file} ve {out} yer tutucuları kullanılır.

    Örn. TYMM_TTS_CMD="espeak-ng -v tr -f {text_file} -w {out}"
    """

    def __init__(self, template: str, timeout: int = 120) -> None:
        if "{out}" not in template:
            raise TTSError("TYMM_TTS_CMD içinde {out} bulunmalı")
        self.template, self.timeout = template, timeout

    def synth(self, text: str, out_wav: Path) -> float:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as f:
            f.write(text)
            tf = f.name
        try:
            cmd = [a.format(text_file=tf, out=str(out_wav)) for a in shlex.split(self.template)]
            r = subprocess.run(cmd, capture_output=True, timeout=self.timeout, check=False)
            if r.returncode != 0 or not out_wav.exists():
                raise TTSError(f"TTS komutu başarısız: {r.stderr.decode(errors='replace')[:300]}")
        except (OSError, subprocess.TimeoutExpired) as e:
            raise TTSError(f"TTS çalıştırılamadı: {e}") from e
        finally:
            Path(tf).unlink(missing_ok=True)
        return wav_seconds(out_wav)


def tts_from_env() -> TTS:
    cmd = os.environ.get("TYMM_TTS_CMD", "").strip()
    return CommandTTS(cmd) if cmd else SilentTTS()
