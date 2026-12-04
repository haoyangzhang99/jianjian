"""--loudness: the edited audio is normalised before encoding, and the MP4's loudness is reported."""
import subprocess

import pytest

from jianjian.util import find_ffmpeg

FF = find_ffmpeg()


def test_loudness_target_defaults_to_minus_14_for_shorts_only():
    from jianjian.edit import loudness_target as _loudness_target
    assert _loudness_target("auto", "shorts") == -14.0
    assert _loudness_target("auto", "podcast") is None
    assert _loudness_target("off", "shorts") is None
    assert _loudness_target("-16", "podcast") == -16.0


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
def test_a_quiet_recording_is_brought_to_the_target(tmp_path):
    from jianjian.inserts import loudness
    from jianjian.render import normalize_wav
    wav = str(tmp_path / "quiet.wav")
    # speech-like level: pink noise bursts, far too quiet (about -35 LUFS), like a phone held at arm's length
    subprocess.run([FF, "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=c=pink:a=0.02:d=8:r=48000",
                    "-af", "volume='if(lt(mod(t,1),0.7),1,0.05)':eval=frame", "-c:a", "pcm_s16le", wav], check=True)
    before, _ = loudness(FF, wav)
    assert before < -25
    r = normalize_wav(FF, wav, -14.0)
    after, peak = loudness(FF, wav)
    assert abs(after - (-14.0)) <= 1.0
    assert peak <= -1.0 + 0.3
    assert r["mode"] in ("linear", "dynamic") and abs(r["before"] - before) < 1.0
