"""End to end without models: a generated video through the real edit, render and checks
(tools/vm_smoke.py stands in silence detection for VAD and placeholder text for Whisper and the
translation). Runs wherever ffmpeg with libass is installed, CI included."""
import json
import os
import runpy
import shutil
import subprocess
import sys

import pytest

from jianjian.util import ffmpeg_caps, find_ffmpeg

FF = find_ffmpeg()
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
pytestmark = pytest.mark.skipif(not (FF and shutil.which("ffmpeg") and ffmpeg_caps(FF)["libass"]),
                                reason="needs ffmpeg with libass on the PATH")


def test_a_generated_talk_is_cut_subtitled_rendered_and_checked(tmp_path, monkeypatch):
    src = tmp_path / "talk.mp4"
    # 3.5 s of tone, 1.5 s of silence, four times: the long pauses must go
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=20", "-f", "lavfi",
                    "-i", "sine=f=330:duration=20", "-af", "volume=enable='between(mod(t,5),3.5,5)':volume=0",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    out = tmp_path / "out"
    smoke = runpy.run_path(os.path.join(TOOLS, "vm_smoke.py"), run_name="vm_smoke")
    monkeypatch.setattr(sys, "argv", ["vm_smoke.py", str(src), "--out", str(out), "--encoder", "libx264"])
    assert smoke["main"]() == 0
    rep = json.load(open(out / "report.json"))
    mp4 = rep["render"]["file"]
    assert os.path.isfile(mp4) and rep["render"].get("burned_subtitles")
    from jianjian.media import probe
    d = probe(mp4).duration
    assert 14.0 < d < 19.0, d                          # pauses shortened, speech kept
    assert "- Check: OK" in open(out / "report.md", encoding="utf-8").read()
    zh = open(out / "talk.zh.srt", encoding="utf-8").read()
    assert "测试字幕第1段" in zh and "测试字幕第4段" in zh
    # stills of the result, as an agent would check it
    from jianjian.cli import main
    assert main(["frames", mp4, "1", "5", "-o", str(tmp_path / "sheet.jpg")]) == 0
    assert (tmp_path / "sheet.jpg").stat().st_size > 1000
