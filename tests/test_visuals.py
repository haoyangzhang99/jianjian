"""jianjian visuals (visuals.py): words on the finished timeline, anchors, and the built page.
No rendering (HyperFrames needs Node and a download)."""
import json
import os

import pytest

from jianjian import visuals as vz
from jianjian.cuts import KeepRange


def w(t, s, e):
    return {"w": t, "s": s, "e": e}


WORDS = [w("Three", 1.0, 1.3), w("small", 1.3, 1.6), w("habits.", 1.6, 2.0),
         w("The", 5.0, 5.2), w("first", 5.2, 5.5), w("one", 5.5, 5.7), w("is", 5.7, 5.8), w("water.", 5.8, 6.3),
         w("喝", 8.0, 8.2), w("一杯", 8.2, 8.5), w("水", 8.5, 8.7), w("first", 9.0, 9.3)]
KEEPS = [KeepRange(0.0, 3.0, 0.0), KeepRange(4.5, 10.0, 3.0)]   # 1.5 s cut out between 3.0 and 4.5


def test_words_follow_the_cut_and_the_speed():
    fw = vz.final_words(WORDS, KEEPS, 1.5)
    assert fw[0] == {"w": "Three", "t": round(1.0 / 1.5, 3), "te": round(1.3 / 1.5, 3)}
    assert next(x for x in fw if x["w"] == "The")["t"] == round((3.0 + 0.5) / 1.5, 3)
    assert len(fw) == len(WORDS)


def test_anchors_match_letters_and_chinese_with_nth_and_offset():
    A = vz.Anchors(vz.final_words(WORDS, KEEPS, 1.0))
    assert A.resolve("small habits", 0) == 1.3
    assert A.resolve("THE FIRST one", 0) == 3.5
    assert A.resolve("一杯水", 0) == 6.7                      # "一杯" at 8.2, minus the 1.5 s cut
    assert A.resolve("#2:first", 0) == 7.5
    assert A.resolve("first+0.25", 4.0) == 7.75               # the first "first" after 4 s
    assert A.resolve("^-0.1", 0, start=2.0) == 1.9
    with pytest.raises(vz.VisualsError, match="anchor not found"):
        A.resolve("four habits", 0)


def make_edit(tmp_path, burned=False):
    ed = tmp_path / "talk_edit"
    (ed / "work").mkdir(parents=True)
    json.dump({"input": str(tmp_path / "talk.mov"), "speed": 1.0, "media": {"width": 1080, "height": 1920},
               "render": {"file": "", "burned_subtitles": burned}}, open(ed / "report.json", "w"))
    json.dump({"settings": {"fps": 30}, "keep_ranges": [[k.src_start, k.src_end, k.tl_start] for k in KEEPS]},
              open(ed / "cuts.json", "w"))
    json.dump({"words": WORDS}, open(ed / "work" / "transcript.json", "w"))
    (ed / "talk.zh.srt").write_text("1\n00:00:00,900 --> 00:00:01,900\n三个小习惯\n\n2\n00:00:03,400 --> 00:00:04,800\n第一个是喝水\n")
    return ed


def test_new_and_build_write_a_page_with_resolved_times(tmp_path):
    ed = make_edit(tmp_path)
    proj = tmp_path / "talk_edit_visuals"
    r = vz.new_project(str(ed), str(proj), "plain", "zh")
    assert r["orientation"] == "portrait" and (proj / "scenes" / "00_examples.html").exists()
    (proj / "scenes" / "10_a.html").write_text(
        '<scene id="title" from="three small" spk="big"><div class="L"><div class="h1" data-at="habits">x</div></div></scene>\n'
        '<scene id="list" from="the first one" spk="small"><div class="F"><div data-lit="water">1</div>'
        '<div data-at="^+0.2">2</div></div></scene>\n'
        '<script type="scene">JJ.hooks.list = (tl, S, el) => {};</script>')
    (proj / "chapters.tsv").write_text("# x\nStart\t\nWater\tthe first one\n")
    b = vz.build_page(str(proj))
    page = open(b["page"], encoding="utf-8").read()
    assert b["size"] == (1080, 1920) and [s["id"] for s in b["scenes"]] == ["title", "list"]
    assert b["scenes"][0]["s"] == 0.9 and b["scenes"][1]["s"] == 3.4 and b["scenes"][1]["spk"] == "small"
    assert 'data-at="1.6"' in page and 'data-lit="4.3"' in page and 'data-at="3.6"' in page
    assert "JJ.hooks.list" in page and "JJ.run(D, tl" in page and "三个小习惯" in page
    assert not [x for x in ("__W__", "__SCENES__", "__RUNTIME__") if x in page]
    assert b["chapters"] == 2 and "Three small habits" not in page  # examples stay out (they are a comment)
    t = json.load(open(proj / "hf" / "timing.json"))
    assert t["dur"] == round(round((8.5 + vz.HOLD) * 30) / 30, 4) and t["focus"] == vz.FOCUS["portrait"]


def test_build_names_the_scene_whose_anchor_is_missing(tmp_path):
    ed = make_edit(tmp_path)
    proj = tmp_path / "v"
    vz.new_project(str(ed), str(proj), "plain", "none")
    (proj / "scenes" / "10.html").write_text('<scene id="oops" from="four habits"><div></div></scene>')
    with pytest.raises(vz.VisualsError, match="four habits"):
        vz.build_page(str(proj))


def test_new_refuses_an_mp4_with_burned_subtitles(tmp_path):
    ed = make_edit(tmp_path, burned=True)
    with pytest.raises(vz.VisualsError, match="--no-burn"):
        vz.new_project(str(ed), str(tmp_path / "v"), "plain", "zh")
    assert vz.new_project(str(ed), str(tmp_path / "v"), "plain", "none")["project"]


def test_parse_srt(tmp_path):
    p = tmp_path / "a.srt"
    p.write_text("1\n00:01:02,500 --> 00:01:04,000\nline one\nline two\n\n2\n00:01:05,000 --> 00:01:06,000\nx\n")
    assert vz.parse_srt(str(p))[0] == {"s": 62.5, "e": 64.0, "lines": ["line one", "line two"]}
    assert os.path.isfile(os.path.join(vz.TEMPLATES, "runtime.js"))


def test_localize_picks_the_versions_text():
    body = '<div><t en="Three habits" zh="三个习惯"></t> / <t en="x" zh="y"/></div>'
    assert vz.localize(body, "zh", "s") == "<div>三个习惯 / y</div>"
    assert vz.localize(body, "en", "s") == "<div>Three habits / x</div>"
    assert vz.localize(body, None, "s") == "<div>Three habits / x</div>"
    with pytest.raises(vz.VisualsError, match="no zh text"):
        vz.localize('<t en="only English"></t>', "zh", "scene a")


def test_two_versions_build_two_pages_with_their_own_subtitles_and_text(tmp_path):
    ed = make_edit(tmp_path)
    (ed / "talk.en.srt").write_text("1\n00:00:00,900 --> 00:00:01,900\nThree small habits\n")
    proj = tmp_path / "v"
    vz.new_project(str(ed), str(proj), "plain", "zh", ["en", "zh"])
    assert vz.versions(json.load(open(proj / "visuals.json"))) == ["en", "zh"]
    (proj / "scenes" / "10.html").write_text(
        '<scene id="a" from="three small"><div class="F"><div data-at="habits"><t en="Habits" zh="习惯"></t></div>'
        '<p lang="en">only in English</p></div></scene>')
    en, zh = vz.build_page(str(proj), version="en"), vz.build_page(str(proj), version="zh")
    pe, pz = open(en["page"], encoding="utf-8").read(), open(zh["page"], encoding="utf-8").read()
    assert en["hf"].endswith("hf_en") and zh["hf"].endswith("hf_zh")
    assert "Three small habits" in pe and ">Habits<" in pe and "三个小习惯" not in pe
    assert "三个小习惯" in pz and ">习惯<" in pz and ">Habits<" not in pz
    assert '"text": "en"' in pe and '"text": "zh"' in pz and 'lang="en"' in pz   # hidden by the runtime in zh


def test_a_version_without_its_subtitles_is_refused(tmp_path):
    ed = make_edit(tmp_path)                       # has zh subtitles only
    proj = tmp_path / "v"
    vz.new_project(str(ed), str(proj), "plain", "zh", ["en", "zh"])
    with pytest.raises(vz.VisualsError, match="--subs bi"):
        vz.build_page(str(proj), version="en")
