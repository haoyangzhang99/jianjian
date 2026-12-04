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


def test_each_subtitle_style_fits_its_default_line_length(tmp_path):
    from jianjian.subs import SUB_STYLES, sub_style_max_chars, write_ass
    for name, st in SUB_STYLES.items():
        for w, h in ((1920, 1080), (1080, 1920)):
            write_ass(str(tmp_path / "s.ass"), [], w, h, "PingFang SC", style=name)
            got = _style(tmp_path / "s.ass")
            pad = 2 * st["outline"] if st["border"] == 3 else 0
            assert sub_style_max_chars(name, h > w) * got["size"] + pad <= w - got["margin_l"] - got["margin_r"], (name, w)
    assert sub_style_max_chars("outline", False) == 20 and sub_style_max_chars("bold", True) < sub_style_max_chars("outline", True)


def test_box_and_bold_styles_set_the_border_and_weight(tmp_path):
    from jianjian.subs import write_ass
    write_ass(str(tmp_path / "b.ass"), [], 1080, 1920, "PingFang SC", style="box")
    f = [x for x in open(tmp_path / "b.ass", encoding="utf-8") if x.startswith("Style: Bi,")][0].split(",")
    assert f[15] == "3" and f[5] == "&H50000000"          # a box behind each line, filled with OutlineColour
    write_ass(str(tmp_path / "d.ass"), [], 1080, 1920, "PingFang SC", style="bold")
    f = [x for x in open(tmp_path / "d.ass", encoding="utf-8") if x.startswith("Style: Bi,")][0].split(",")
    assert f[7] == "-1" and int(f[2]) == 66 and f[15] == "1"


def _chars(text, t0=0.0, step=0.15, pauses=()):
    out, t = [], t0
    for i, ch in enumerate(text):
        if i in pauses:
            t += 0.3
        out.append({"w": ch, "s": round(t, 2), "e": round(t + step, 2)})
        t += step
    return out


def test_short_lines_break_between_words_not_inside_them():
    from jianjian.subs import CueSettings, build_cues
    # Whisper gives Chinese one character at a time with no pause between: the old hard break cut 经|济
    words = _chars("然后我们改革开放之后经历了经济的腾飞吃饱穿暖自然之后就要解决什么是美的问题")
    cues = build_cues(words, CueSettings(max_units=12))
    texts = [c.text for c in cues]
    assert "".join(texts) == "".join(w["w"] for w in words)
    for a, b in zip(texts, texts[1:]):
        assert (a[-1], b[0]) not in {("经", "济"), ("改", "革"), ("解", "决"), ("腾", "飞"), ("问", "题")}, texts
        assert a[-1] not in "是的就" and b[0] not in "的了", texts
    assert all(len(t) <= 12 for t in texts)


def test_a_long_line_breaks_at_the_pause():
    from jianjian.subs import CueSettings, build_cues
    words = _chars("我们今天来聊一聊为什么早上起床这么难", pauses=(8,))   # a pause after 聊一聊
    assert [c.text for c in build_cues(words, CueSettings(max_units=12))][0] == "我们今天来聊一聊"


def test_english_first_bilingual_subtitles(tmp_path):
    from jianjian.subs import Cue, write_ass, write_srt
    c = Cue(1, 0.0, 2.0, "zh", "早上好", "Good morning", 0.0, 2.0)
    write_srt(str(tmp_path / "b.srt"), [c], "bi", order=("en", "zh"))
    assert open(tmp_path / "b.srt", encoding="utf-8").read().split("\n")[2:4] == ["Good morning", "早上好"]
    write_ass(str(tmp_path / "b.ass"), [c], 1080, 1920, "PingFang SC", order=("en", "zh"))
    line = [x for x in open(tmp_path / "b.ass", encoding="utf-8") if x.startswith("Dialogue")][0]
    assert line.rstrip().endswith("Good morning\\N{\\fs46\\c&H00E6E6E6&}早上好")


def test_a_split_translation_line_does_not_start_with_de():
    from jianjian.translate import split_translation
    parts = split_translation("不会因为德克萨斯州的规定而被剥夺投票权。", [3, 2], "zh")
    assert len(parts) == 2 and not parts[1].startswith("的") and "".join(parts).startswith("不会因为德克萨斯州的规定")


def test_chinese_only_subtitles_of_an_english_talk_follow_the_translated_sentence():
    from jianjian.subs import Cue, reflow_translation
    from jianjian.translate import split_translation
    en = ["I thought that if I was careful enough that I would", "be able to vote like normal and I wouldn't be",
          "disenfranchised by the state of Texas."]
    zh = "我以为只要小心点，就能像平时一样投票，不会因为德克萨斯州的规定而被剥夺投票权。"
    pieces = split_translation(zh, [len(x) for x in en], "zh")
    cues = [Cue(i + 1, 2.0 * i, 2.0 * i + 1.9, "en", t, p, 2.0 * i, 2.0 * i + 1.9, zh)
            for i, (t, p) in enumerate(zip(en, pieces))]
    out = reflow_translation(cues, 16)
    lines = [c.zh for c in out]
    assert "".join(lines).replace("，", "") == zh.replace("，", "")
    assert all(len(x) <= 16 for x in lines) and not any(x.startswith("的") for x in lines), lines
    assert out[0].tl_start == 0.0 and out[-1].tl_end == 5.9
    assert all(a.tl_end <= b.tl_start + 1e-6 for a, b in zip(out, out[1:]))
    # a line corrected by hand in cues.json wins over the stored sentence
    cues[2].translation = "而被剥夺选举权。"
    assert reflow_translation(cues, 16)[-1].zh.endswith("选举权。")
