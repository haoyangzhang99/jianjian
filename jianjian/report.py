"""report.md: what a `jianjian edit` run did, in plain words, from its report.json."""
from __future__ import annotations

import json
import os

from .media import HDR_TRANSFERS
from .render import QUIET_LUFS
from .util import fmt_dur


def _patch_lines(t: dict) -> list:
    out = []
    for label, p in (("transcript", t.get("patch")), ("verbatim transcript", t.get("verbatim_patch"))):
        if p:
            s = f"- Hand fixes (work/transcript.patch.json) applied to the {label}: {p['applied']}"
            if p["missed"]:
                s += f"; **{len(p['missed'])} found no word**: " + ", ".join(
                    f"\"{m.get('word', '')}\" at {m.get('at', '?')}s" for m in p["missed"]) + " (fix their times)"
            out.append(s)
    return out


def _gap_lines(g) -> list:
    if not g or not g.get("found"):
        return []
    secs = sum(b - x for x, b in g["found"])
    s = (f"- Speech the whole-file transcript missed: {len(g['found'])} stretch(es), {secs:.0f}s; "
         f"{g['words_added']} words added by transcribing them on their own")
    if g.get("left"):
        s += "; still no words at " + ", ".join(f"{fmt_dur(x)}-{fmt_dur(b)}" for x, b in g["left"]) + " (listen there)"
    return [s]


def _loudness_line(v: dict) -> str:
    ld, n = v["loudness"], v.get("loudnorm")
    fmt = lambda x: "?" if x is None else f"{x:.1f}"  # noqa: E731
    s = f"- Loudness: {fmt(ld.get('lufs'))} LUFS, true peak {fmt(ld.get('true_peak'))} dBTP"
    if n:
        s += f" (normalised from {n['before']:.1f} to {n['target']:.0f} LUFS, {n['mode']}"
        s += ("; the peaks left no room for one gain, so loudnorm compressed it: listen for pumping)"
              if n["mode"] == "dynamic" else ")")
    elif ld.get("lufs") is not None and ld["lufs"] < QUIET_LUFS:
        s += " — quiet for a feed; rerun with --loudness -14"
    return s


def _listen_lines(v) -> list:
    """The places to listen to first (review.py), in the edit's time."""
    if not v:
        return []
    from .review import MAX_POINTS, clock
    pts = v["listen"]
    out = ["", "## Listen to these first", ""]
    if not pts:
        return out + ["Nothing stood out: no content cuts, inserted clips or cut edges in sound, and every "
                      "stretch of speech has a subtitle. Watch it through once."]
    out += ["Times are in the exported video. Most likely to sound wrong first.", ""]
    out += [f"- **{clock(p['t'])}** — {p['why']}" for p in pts[:MAX_POINTS]]
    if len(pts) > MAX_POINTS:
        out.append(f"- … and {len(pts) - MAX_POINTS} more in report.json (`review.listen`)")
    checks = [f"pause cuts that took out a transcript word: {len(v['eaten_words'])}",
              f"scraps under 0.8 s next to a content cut: {len(v['short_leftovers'])}",
              f"speech without subtitles: {len(v['uncovered_speech'])} stretch(es)"]
    out += ["", "Checks: " + "; ".join(checks) + "."]
    return out


def write_report_md(path: str, r: dict) -> None:
    c, m = r.get("cuts", {}), r.get("media", {})
    lines = [f"# Edit report — {os.path.basename(r['input'])}", "",
             f"- Source: `{r['input']}` ({fmt_dur(m.get('duration', 0))}, {m.get('width')}x{m.get('height')}"
             f"{', stored rotated ' + str(m['rotation']) + '°' if m.get('rotation') else ''}"
             f"{', HDR ' + HDR_TRANSFERS[m['color_transfer']] if m.get('color_transfer') in HDR_TRANSFERS else ''})",
             f"- Edited length: {fmt_dur(c.get('edited_duration', 0) / r.get('speed', 1.0))}"
             f"{' at ' + str(r['speed']) + 'x speed' if r.get('speed') else ''} — removed {c.get('num_cuts')} pauses/fillers, "
             f"{c.get('removed_seconds')}s ({c.get('removed_percent')}%), longest {c.get('longest_cut')}s",
             f"- Pause preset: no cuts (--no-cut)" if c.get('preset') == "no cuts" else
             f"- Pause preset: {c.get('preset')} — max_pause={c.get('settings', {}).get('max_pause')}s, "
             f"keep_pause={c.get('settings', {}).get('keep_pause')}s",
             f"- Transcript: language={r.get('transcript', {}).get('language')}, "
             f"model={r.get('transcript', {}).get('model')}, words={r.get('transcript', {}).get('words')}",
             *([f"- Brief: {r['brief']['recipe']} (`{r['brief']['file']}`); stops for the user: "
                f"{', '.join(c['id'] for c in r['brief']['checkpoints'])}"] if r.get("brief") else []),
             *_gap_lines(r.get("transcript", {}).get("gaps")),
             *_patch_lines(r.get("transcript", {})),
             f"- Subtitles: {r.get('subtitles', {}).get('lines')} lines "
             f"(zh {r.get('subtitles', {}).get('zh')}, en {r.get('subtitles', {}).get('en')}"
             + (f"; style {r['subtitles']['style']}, up to {r['subtitles']['max_chars']:g} characters a line"
                if r.get("subtitles", {}).get("style") and r["subtitles"].get("max_chars") else "") + ")"]
    e = c.get("edges")
    if e:
        lines.append(f"- Cut edges in audible sound: {e['edges_in_sound']} (before moving them to quiet points: "
                     f"{e['edges_in_sound_before']}); {e['moved']} cuts moved, {e['split']} split around a sound, "
                     f"{e['dropped']} dropped (pause kept or glued filler left in)")
    h = r.get("hook")
    if h:
        lines.append(f"- Cold open: {', '.join(f'{x:.2f}-{y:.2f}s' for x, y in h['spans'])} plays first "
                     f"({h['seconds']}s, {'moved' if h['mode'] == 'move' else 'teaser: also kept in place'})")
    for x in r.get("inserts", []):
        lines.append(f"- Inserted clip `{os.path.basename(x['clip'])}` at {fmt_dur(x.get('edit_time', 0))} in the edit "
                     f"({x.get('edit_seconds')}s, loudness {x['gain_db']:+.1f} dB)")
    fz = r.get("fillers")
    if fz:
        lines.append(f"- Filler words: cut {sum(fz['cut'].values())} of {fz['candidates']} candidates "
                     f"{fz['cut']}, {fz['seconds']}s ({'reviewed' if fz['reviewed'] else 'automatic only'}; "
                     f"see fillers_review.md)")
    if fz and fz.get("content_suggested"):
        lines.append(f"- Content cuts: {fz['content_suggested']} suggested, {fz['content_cut']} approved "
                     f"(see fillers_review.md)")
    for m in r.get("animations", []):
        lines.append(f"- Animation {fmt_dur(m['start'])}-{fmt_dur(m['end'])}: `{os.path.basename(m['file'])}`")
    for m in r.get("broll", []):
        lines.append(f"- B-roll insert point at {fmt_dur(m['edit_time'])} in the edit: \"{m['text']}\"")
    t = r.get("translation")
    if t:
        lines.append(f"- Translation: {json.dumps(t, ensure_ascii=False)}")
    lines += _listen_lines(r.get("review"))
    k = r.get("kdenlive")
    if k:
        lines += ["", "## Kdenlive project", f"- File: `{k['file']}` (open it in Kdenlive; subtitles in "
                  f"`{os.path.basename(k['file'])}.ass`)",
                  f"- Check: {'OK' if k['check']['ok'] else k['check']['problems']}",
                  f"- Tracks: " + ", ".join(f"{t['type']}:{t['name']} ({t['segments']})" for t in k["check"]["tracks"])]
    v = r.get("render")
    if v:
        ck = v["check"]
        lines += ["", "## Exported MP4", f"- File: `{v['file']}`",
                  f"- Encoder: {v['encoder']}, burned subtitles: {v['burned_subtitles']}, {v['seconds']}s",
                  *([f"- Colour: {v['hdr_to_sdr']} (HDR) source tone-mapped to BT.709 SDR"] if v.get("hdr_to_sdr") else []),
                  *([_loudness_line(v)] if v.get("loudness") else []),
                  f"- Duration {ck['duration_s']}s (expected {ck['expected_s']}s)",
                  f"- A/V sync probes (offset vs expected audio): " +
                  ", ".join(f"{p['t']}s: {p['offset_ms']:+.0f}ms (r={p['corr']})" for p in ck["sync_probes"]),
                  f"- Check: {'OK' if ck['ok'] else ck['problems']}"]
    lines += ["", f"Total time: {fmt_dur(r.get('total_seconds', 0))}", ""]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
