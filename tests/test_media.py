"""Phone recordings: a rotation tag (display matrix) and HDR (HLG) colour. Synthetic files, needs ffmpeg."""
import importlib.util
import os
import subprocess

import pytest

from jianjian.cuts import keep_ranges_from_cuts
from jianjian.media import probe, stream_details
from jianjian.util import ffmpeg_caps, find_ffmpeg

FF = find_ffmpeg()
pytestmark = pytest.mark.skipif(not FF, reason="needs ffmpeg")
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")


def run(*args):
    subprocess.run([FF, "-v", "error", "-y", *args], check=True)


def landscape_with_rotation(path, rotation=90, extra=()):
    """320x180 frames stored with a display matrix, like a phone held upright (displays as 180x320)."""
    raw = str(path) + ".raw.mp4"
    run("-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=3", "-f", "lavfi", "-i", "sine=f=440:duration=3",
        *extra, "-c:a", "aac", "-shortest", raw)
    run("-display_rotation", str(rotation), "-i", raw, "-c", "copy", str(path))
    return str(path)


def test_probe_reports_the_displayed_size_of_a_rotated_recording(tmp_path):
    src = landscape_with_rotation(tmp_path / "phone.mov", extra=("-c:v", "libx264", "-pix_fmt", "yuv420p"))
    info = probe(src)
    assert (info.width, info.height, info.rotation) == (180, 320, 90)


def test_render_of_a_rotated_recording_is_upright_with_no_rotation_tag(tmp_path):
    from jianjian.render import render
    src = landscape_with_rotation(tmp_path / "phone.mov", extra=("-c:v", "libx264", "-pix_fmt", "yuv420p"))
    info = probe(src)
    out = str(tmp_path / "out.mp4")
    render(src, out, keep_ranges_from_cuts([(1.0, 1.5)], info.duration, 30), info, ffmpeg_caps(FF), fps=30,
           encoder="libx264")
    got = probe(out)
    assert (got.width, got.height, got.rotation) == (180, 320, 0)


def test_hlg_recording_is_tone_mapped_and_tagged_bt709(tmp_path):
    from jianjian.render import render
    caps = ffmpeg_caps(FF)
    if not caps.get("zscale") or not caps.get("libx264"):
        pytest.skip("needs an ffmpeg with zscale and libx264")
    src = str(tmp_path / "hlg.mov")
    run("-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=3", "-f", "lavfi", "-i", "sine=f=440:duration=3",
        # output-side -color_trc isn't written by libx264 in ffmpeg 7; tag the frames instead
        "-vf", "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
        "-c:v", "libx264", "-c:a", "aac", "-shortest", src)
    info = probe(src)
    assert info.hdr == "HLG"
    out = str(tmp_path / "out.mp4")
    r = render(src, out, keep_ranges_from_cuts([], info.duration, 30), info, caps, fps=30, encoder="libx264")
    assert r["hdr_to_sdr"] == "HLG"
    assert stream_details(out)["color_transfer"] == "bt709"
    assert probe(out).hdr == ""


def test_assemble_takes_drops_a_leftover_rotation_tag(tmp_path):
    import sys
    sys.path.insert(0, TOOLS)
    spec = importlib.util.spec_from_file_location("assemble_takes", os.path.join(TOOLS, "assemble_takes.py"))
    takes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(takes)
    # upright 180x320 frames that still carry a 90° tag: players would turn them on their side
    upright = str(tmp_path / "upright.mov")
    run("-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", upright)
    bad = str(tmp_path / "bad.mov")
    run("-display_rotation", "90", "-i", upright, "-c", "copy", bad)
    assert stream_details(bad)["rotation"] == 90
    takes.unrotate(bad)
    got = probe(bad)
    assert (got.width, got.height, got.rotation) == (180, 320, 0)
    # and a whole assembly from a rotated source comes out upright and untagged
    src = landscape_with_rotation(tmp_path / "phone.mov", extra=("-c:v", "libx264", "-pix_fmt", "yuv420p"))
    out = str(tmp_path / "assembled.mov")
    takes.encode([{"src": "source", "s": 0.0, "e": 1.0, "gain_db": 0.0},
                  {"src": "source", "s": 2.0, "e": 3.0, "gain_db": 0.0}], src, out, 30)
    got = probe(out)
    assert (got.width, got.height, got.rotation) == (180, 320, 0)


def test_edit_frame_rate_follows_the_source():
    from jianjian.media import output_fps
    assert [output_fps(x) for x in (29.97, 30.0, 59.94, 60.0, 25.0, 23.976, 15.0, 120.0)] == [30, 30, 60, 60, 25, 24, 30, 30]


def test_frames_makes_one_labelled_sheet(tmp_path):
    from jianjian.frames import contact_sheet, even_times
    src = str(tmp_path / "v.mp4")
    run("-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", src)
    assert even_times(4.0, 4) == [0.5, 1.5, 2.5, 3.5]
    out = str(tmp_path / "sheet.jpg")
    r = contact_sheet(src, [0.5, 1.5, 3.0], out, width=160, cols=2)
    got = probe(out)
    assert (got.width, got.height) == (320, 180) and r["rows"] == 2
    with pytest.raises(ValueError):
        contact_sheet(src, [9.0], out)
