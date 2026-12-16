"""Animasyonlu ders videosu hattı: senaryo -> matematik doğrulama -> TTS -> sahne -> mp4 + altyazı.

Kapı: senaryodaki ardışık denklemler SymPy ile denk olmak zorundadır; yanlış matematikli video üretilemez.
"""
from .build import BuildResult, build_video
from .script import Beat, LessonScript, ScriptError, parse_script

__all__ = ["Beat", "BuildResult", "LessonScript", "ScriptError", "build_video", "parse_script"]
