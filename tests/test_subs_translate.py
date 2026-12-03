from conftest import words

from jianjian.subs import CueSettings, _ends_sentence, build_cues
from jianjian.translate import sentence_groups, split_translation


def test_sentence_end_detection():
    assert _ends_sentence("planned.") and _ends_sentence("right?") and _ends_sentence("好。")
    assert not _ends_sentence("U.S.") and not _ends_sentence("Mr.") and not _ends_sentence("well,")


def test_short_scraps_merge_into_a_neighbour():
    w = words(("Yeah,", 0.0, 0.3), ("you", 0.4, 0.6), ("don't", 0.6, 0.8), ("live", 0.8, 1.0),
              ("here", 1.0, 1.3), ("now,", 1.3, 1.6), ("man.", 2.0, 2.3))
    cues = build_cues(w, CueSettings(max_units=8))
    assert all(len(c.text.split()) > 1 for c in cues)
    assert cues[-1].text.endswith("man.")


def test_split_translation_keeps_words_and_latin_names_whole():
    pieces = split_translation("这几年我最开心的事情之一就是认识了Mary Smith。", [58, 16], "zh")
    assert len(pieces) == 2 and "Mary Smith" in pieces[1]
    pieces = split_translation("这个项目还要两个星期，你知道吗？", [45, 9], "zh")
    assert pieces[0].endswith("两个星期")
    pieces = split_translation("那位演员Jean-Luc Picard演得非常好。", [60, 25], "zh")
    assert "".join(pieces).count("Jean-Luc Picard") == 1 and not any(p.startswith("Picard") for p in pieces)
    assert split_translation("是的。", [5, 5], "zh") == ["是的。", "是的。"]  # too short to split


def test_sentence_groups_follow_sentence_ends():
    from jianjian.subs import Cue
    cues = [Cue(1, 0, 1, "en", "It was one of my"), Cue(2, 1, 2, "en", "favourite days."),
            Cue(3, 2.1, 3, "en", "Also, my name is Sam.")]
    assert [[c.id for c in g] for g in sentence_groups(cues)] == [[1, 2], [3]]


def _style(path):
    line = next(l for l in open(path, encoding="utf-8") if l.startswith("Style: Bi,"))
    f = line.split(",")
    return {"size": int(f[2]), "margin_l": int(f[19]), "margin_r": int(f[20]), "margin_v": int(f[21])}


def test_landscape_subtitle_style_is_unchanged(tmp_path):
    from jianjian.subs import write_ass
    write_ass(str(tmp_path / "a.ass"), [], 1920, 1080, "PingFang SC")
    assert _style(tmp_path / "a.ass") == {"size": 54, "margin_l": 80, "margin_r": 80, "margin_v": 48}


def test_vertical_subtitles_scale_with_the_short_side_and_sit_at_chest_height(tmp_path):
    from jianjian.subs import write_ass
    write_ass(str(tmp_path / "v.ass"), [], 1080, 1920, "PingFang SC")
    st = _style(tmp_path / "v.ass")
    assert st["margin_v"] == 380 and st["margin_r"] >= 150      # bottom edge near y 1540, clear of app buttons
    assert 16 * st["size"] <= 1080 - st["margin_l"] - st["margin_r"]  # 16 Chinese characters fit one line


def test_sixteen_chinese_characters_render_on_one_line_in_a_vertical_video(tmp_path):
    import subprocess

    import pytest

    from jianjian.subs import Cue, write_ass
    from jianjian.util import ffmpeg_caps, find_ffmpeg
    ff = find_ffmpeg()
    if not ff or not ffmpeg_caps(ff)["libass"]:
        pytest.skip("needs an ffmpeg with libass")
    cue = Cue(0, 0.0, 2.0, "zh", "这是一条用来测试竖屏字幕宽度的句子", tl_start=0.0, tl_end=2.0)
    assert len(cue.text) == 17
    cue.text = cue.text[:16]
    write_ass(str(tmp_path / "v.ass"), [cue], 1080, 1920, "PingFang SC", order=("zh",))
    raw = subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1080x1920:d=1", "-vf",
                          "subtitles=v.ass,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"],
                         cwd=tmp_path, capture_output=True, check=True).stdout
    rows = [y for y in range(1920) if max(raw[y * 1080:(y + 1) * 1080]) > 200]
    assert rows, "no subtitle drawn"
    assert rows[-1] - rows[0] < 90       # one line of ~50 px type, not two
    assert 1450 < rows[-1] < 1560        # at chest height
