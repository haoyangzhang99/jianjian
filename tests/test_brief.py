"""Before an edit: intake asks at most four questions, brief turns answers into settings and a
confirmation sheet, and edit won't run on an unconfirmed brief. No models needed."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from jianjian import brief as bf
from jianjian.util import find_ffmpeg

FF = find_ffmpeg()


def facts(duration=40.0, orientation="vertical", scripts=(), language="zh"):
    return {"files": [], "duration": duration, "orientation": orientation, "scripts": list(scripts),
            "language": language}


def test_at_most_four_questions_each_with_a_recommendation_in_both_languages():
    qs = bf.open_questions(facts(), {})
    assert [q["id"] for q in qs] == ["type", "platforms", "clean", "subtitles"]
    for q in qs:
        assert q["zh"] and q["en"] and q["recommended"] in {o["id"] for o in q["options"]}
        assert all(o["zh"] and o["en"] for o in q["options"])


def test_recommendations_follow_the_files():
    assert bf.recommend("type", facts(duration=40 * 60, orientation="horizontal"), {}) == "episode"
    assert bf.recommend("platforms", facts(), {}) == "short"
    assert bf.recommend("clean", facts(scripts=["/x/口播稿.md"]), {"type": "talk"}) == "script"
    assert bf.recommend("clean", facts(), {"type": "episode"}) == "fillers"


def test_answers_from_a_planning_tool_drop_their_questions():
    known = bf.normalize_answers({"platforms": ["x", "youtube", "tiktok", "instagram"], "subtitles": "zh+en",
                                  "speed": 1.2}, "vertical")
    assert known["platforms"] == "short" and known["subtitles"] == "bi"      # a vertical YouTube video is a Short
    assert bf.normalize_answers({"platforms": ["youtube", "tiktok"]}, "horizontal")["platforms"] == "both"
    assert [q["id"] for q in bf.open_questions(facts(), known)] == ["type", "clean"]
    assert [q["id"] for q in bf.open_questions(facts(), {"type": "clips"})] == ["subtitles"]


def test_settings_per_video_type():
    s = bf.settings({"type": "talk", "platforms": "short", "clean": "fillers", "subtitles": "bi"}, facts())
    assert s == {"subs": "bi", "preset": "shorts", "speed": 1.2, "cut_fillers": True, "loudness": -14, "lang": "zh"}
    s = bf.settings({"type": "episode", "platforms": "long", "clean": "pauses", "subtitles": "bi"},
                    facts(language="en"))
    assert s == {"subs": "bi", "preset": "conversation", "speed": 1.05, "lang": "en"}


def test_brief_refuses_open_questions_and_unknown_options(tmp_path):
    with pytest.raises(ValueError, match="clean"):
        bf.make_brief(["v.mov"], {"type": "talk", "platforms": "short", "subtitles": "bi"}, facts(), str(tmp_path))
    with pytest.raises(ValueError, match="platforms"):
        bf.make_brief(["v.mov"], {"type": "talk", "platforms": "tv", "clean": "pauses", "subtitles": "bi"},
                      facts(), str(tmp_path))


def test_sheet_says_what_happens_what_doesnt_and_what_the_user_does(tmp_path):
    b = bf.make_brief(["v.mov"], {"type": "talk-visuals", "platforms": "short", "clean": "script",
                                  "subtitles": "bi"}, facts(), str(tmp_path))
    zh, en = b["sheet"]["zh"], b["sheet"]["en"]
    assert zh.startswith("我会做：") and "我不会做：配乐" in zh and "需要你做：看一遍我标好的稿子" in zh
    assert zh.endswith("可以开始吗？") and en.endswith("Shall I start?")
    assert [c["id"] for c in b["checkpoints"]] == ["marked-transcript", "style", "sample", "subtitles", "final"]
    assert any(c.startswith("jianjian talk transcript") for c in b["commands"]) and b["confirmed"] is None


def test_apply_to_args_fills_only_what_the_command_line_left_at_its_default():
    b = {"settings": {"preset": "shorts", "speed": 1.2, "subs": "zh", "cut_fillers": True, "loudness": -14}}
    a = SimpleNamespace(preset=None, no_cut=False, max_pause=None, keep_pause=None, speed=1.1, subs="bi",
                        cut_fillers=False, lang="auto", loudness="auto")
    bf.apply_to_args(b, a)
    assert (a.preset, a.speed, a.subs, a.cut_fillers, a.loudness) == ("shorts", 1.1, "zh", True, "-14")


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
def test_edit_needs_a_confirmed_brief_or_explicit_settings(tmp_path, capsys):
    from jianjian.cli import main
    v = tmp_path / "talk.mov"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=2", "-f", "lavfi",
                    "-i", "sine=duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(v)], check=True)
    with pytest.raises(SystemExit):
        main(["edit", str(v)])
    assert "no brief for this video yet" in capsys.readouterr().out
    (tmp_path / "ans.json").write_text(json.dumps({"type": "talk", "platforms": "short", "clean": "pauses",
                                                   "subtitles": "zh"}))
    assert main(["brief", str(v), "--answers", str(tmp_path / "ans.json")]) == 0
    assert "我会做：去掉长停顿" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["edit", str(v)])
    assert "isn't confirmed yet" in capsys.readouterr().out
    assert main(["brief", "--confirm", str(tmp_path / "talk_edit")]) == 0
    assert json.loads((tmp_path / "talk_edit" / "brief.json").read_text())["confirmed"]


@pytest.mark.skipif(not FF, reason="needs ffmpeg")
def test_intake_finds_the_script_and_planning_answers(tmp_path, capsys):
    from jianjian.cli import main
    (tmp_path / "raw").mkdir()
    (tmp_path / "working").mkdir()
    v = tmp_path / "raw" / "take.mov"
    subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=180x320:rate=30:duration=2", "-f", "lavfi",
                    "-i", "sine=duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(v)], check=True)
    (tmp_path / "script_v1.md").write_text("# a talk\n")
    (tmp_path / "notes.md").write_text("not a script\n")
    (tmp_path / "working" / "brief_answers.json").write_text(json.dumps(
        {"platforms": ["tiktok", "instagram"], "subtitles": "zh+en", "script": "script_v1.md"}))
    assert main(["intake", str(v), "--no-detect"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["facts"]["orientation"] == "vertical" and d["facts"]["scripts"] == [str(tmp_path / "script_v1.md")]
    assert d["known"]["platforms"] == "short" and d["known"]["script"] == str(tmp_path / "script_v1.md")
    assert [q["id"] for q in d["questions"]] == ["type", "clean"]
    assert next(q for q in d["questions"] if q["id"] == "clean")["recommended"] == "script"


def test_two_language_versions_make_a_clean_bilingual_edit_and_two_visuals_videos(tmp_path):
    assert bf.normalize_answers({"subtitles": "en,zh"}, "vertical")["subtitles"] == "two"
    b = bf.make_brief([str(tmp_path / "v.mov")], {"type": "talk-visuals", "platforms": "short", "clean": "fillers",
                                                  "subtitles": "two"}, facts(language="en"), str(tmp_path))
    assert b["settings"]["subs"] == "bi" and b["settings"]["burn"] is False
    assert "中文字幕版两个视频" in b["sheet"]["zh"]
    cmds = b["commands"]
    assert any(c.startswith("jianjian visuals new ") and c.endswith("v_edit --versions en,zh") for c in cmds)
    assert cmds[-1].startswith("jianjian visuals render ") and cmds[-1].endswith("v_edit_visuals")
    a = SimpleNamespace(preset=None, no_cut=False, max_pause=None, keep_pause=None, speed=1.0, subs="bi",
                        cut_fillers=False, lang="auto", loudness="auto", burn=True)
    bf.apply_to_args(b, a)
    assert a.burn is False and a.subs == "bi"
