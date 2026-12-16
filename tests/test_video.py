import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tymm.seed import seed_graph
from tymm.video import ScriptError, build_video, parse_script
from tymm.video.__main__ import main
from tymm.video.build import slug, vtt
from tymm.video.render import FfmpegSlideRenderer, manim_source
from tymm.video.tts import CommandTTS, SilentTTS, TTSError, estimate_seconds, wav_seconds

GOOD = {"node_id": "eq_one_step", "title": "Tek adımlı denklem", "beats": [
    {"narration": "Denklemimiz şu."},
    {"narration": "Başlangıç.", "equation": "x + 5 = 12"},
    {"narration": "İki taraftan beş çıkar.", "equation": "x + 5 - 5 = 12 - 5"},
    {"narration": "Sonuç.", "equation": "x = 7"},
]}
HAVE_TOOLS = shutil.which("ffmpeg") is not None and FfmpegSlideRenderer.available() and any(
    Path(f).exists() for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                               "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"))


def test_valid_script_parses():
    s = parse_script(GOOD, seed_graph())
    assert len(s.beats) == 4 and s.beats[3].equation == "x = 7"


def test_math_error_blocks_the_video():
    bad = json.loads(json.dumps(GOOD))
    bad["beats"][3]["equation"] = "x = 8"                 # 12 - 5 = 7, 8 değil
    with pytest.raises(ScriptError) as e:
        parse_script(bad, seed_graph())
    assert any("denk değil" in x for x in e.value.errors)


def test_all_errors_reported_together():
    bad = {"node_id": "yok", "title": "", "beats": [{"narration": ""}, {"narration": "a", "equation": "import os"},
                                                    {"narration": "b", "equation": "x = = 3"}]}
    with pytest.raises(ScriptError) as e:
        parse_script(bad, seed_graph())
    text = " | ".join(e.value.errors)
    assert "programda yok" in text and "title" in text and "narration" in text and "denklem geçersiz" in text


@pytest.mark.parametrize("data", [{}, {"node_id": "a", "title": "t", "beats": []},
                                  {"node_id": "a", "title": "t", "beats": [1]}])
def test_malformed_scripts(data):
    with pytest.raises(ScriptError):
        parse_script(data)


def test_beat_limit():
    many = {"node_id": "a", "title": "t", "beats": [{"narration": "x"}] * 41}
    with pytest.raises(ScriptError):
        parse_script(many)


def test_vtt_and_slug():
    s = parse_script(GOOD)
    t = vtt(s, [2.0, 3.5, 1.0, 1.0])
    assert t.startswith("WEBVTT") and "00:00:02.000 --> 00:00:05.500" in t
    assert slug("Tek adımlı Denklem!") == "tek-adimli-denklem" and slug("???") == "ders"


def test_manim_source_is_valid_python_and_injection_safe():
    s = parse_script({"node_id": "a", "title": "t'\"\n__import__('os').system('x')",
                      "beats": [{"narration": "a\"\"\"b'''c", "equation": "x = 1"}]})
    src = manim_source(s, [2.0])
    tree = ast.parse(src)                                   # geçerli Python
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "__import__"]
    assert calls == []                                      # metin içinde kalır, kod olmaz


def test_silent_tts_and_command_tts(tmp_path):
    out = tmp_path / "a.wav"
    secs = SilentTTS().synth("bir iki üç dört beş altı", out)
    assert secs == pytest.approx(wav_seconds(out), abs=0.01) and secs >= 1.5
    assert estimate_seconds("a") == 1.5
    script = ("import sys,wave;t=open(sys.argv[1],encoding='utf-8').read();"
              "w=wave.open(sys.argv[2],'wb');w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);"
              "w.writeframes(b'\\0\\0'*8000*len(t.split()));w.close()")
    f = tmp_path / "tts.py"
    f.write_text(script)
    cmd = CommandTTS(f"{sys.executable} {f} {{text_file}} {{out}}")
    assert cmd.synth("bir iki üç", tmp_path / "b.wav") == pytest.approx(3.0, abs=0.01)
    with pytest.raises(TTSError):
        CommandTTS("echo yok")                              # {out} yok
    with pytest.raises(TTSError):
        CommandTTS(f"{sys.executable} -c pass {{out}}").synth("x", tmp_path / "c.wav")


@pytest.mark.skipif(not HAVE_TOOLS, reason="ffmpeg veya yazı tipi yok")
def test_build_produces_synced_mp4(tmp_path):
    s = parse_script(GOOD, seed_graph())
    r = build_video(s, tmp_path, tts=SilentTTS(), renderer=FfmpegSlideRenderer())
    assert r.mp4.stat().st_size > 5_000 and r.vtt.exists() and (tmp_path / "tek-adimli-denklem.manim.py").exists()
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(r.mp4)],
                           capture_output=True, text=True, check=True)
    assert float(probe.stdout) == pytest.approx(r.seconds, abs=0.6)       # görüntü ve ses süresi tutuyor
    meta = json.loads((tmp_path / "tek-adimli-denklem.json").read_text(encoding="utf-8"))
    assert meta["gorsel"] == "ffmpeg-slayt" and len(meta["sahneler"]) == 4


def test_cli_check_only_and_errors(tmp_path, capsys):
    ok = tmp_path / "s.json"
    ok.write_text(json.dumps(GOOD), encoding="utf-8")
    assert main(["build", str(ok), "--check-only"]) == 0
    bad = tmp_path / "b.json"
    bad.write_text(json.dumps({**GOOD, "beats": [GOOD["beats"][1], {**GOOD["beats"][3], "equation": "x = 9"}]}), encoding="utf-8")
    assert main(["build", str(bad), "--check-only"]) == 1 and "denk değil" in capsys.readouterr().out
    assert main(["build", str(tmp_path / "yok.json")]) == 1


def test_bundled_sample_script_is_mathematically_valid():
    data = json.loads(Path("content/videos/tek-adimli-denklem.json").read_text(encoding="utf-8"))
    assert len(parse_script(data, seed_graph()).beats) == 5
