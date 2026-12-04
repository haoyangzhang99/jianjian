"""The marking transcript (kept for older notes; the commands are now `jianjian talk transcript`
and `jianjian talk diff`).

    .venv/bin/python tools/marking.py make words.json -o transcript.md [--english]
    .venv/bin/python tools/marking.py diff transcript.orig.md transcript.md [--json]
"""
import argparse
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jianjian.talk import clock, diff, lines_from_words, render_transcript  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("words"); m.add_argument("-o", "--out", required=True); m.add_argument("--english", action="store_true")
    d = sub.add_parser("diff")
    d.add_argument("orig"); d.add_argument("edited"); d.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.cmd == "make":
        lines = lines_from_words(json.load(open(a.words, encoding="utf-8"))["words"])
        open(a.out, "w", encoding="utf-8").write(render_transcript(lines, a.english))
        orig = re.sub(r"(\.md)?$", ".orig.md", a.out, count=1)
        shutil.copyfile(a.out, orig)
        print(f"{len(lines)} lines -> {a.out}\nUntouched copy for diffing later: {orig}")
        return
    r = diff(open(a.orig, encoding="utf-8").read(), open(a.edited, encoding="utf-8").read())
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1)); return
    print(f"kept {r['kept']} of {r['of']} lines")
    for x in r["deleted"]:
        print(f"  deleted L{x['line']:03d} [{clock(x['t'])}] {x['text'][:90]}")
    for x in r["changed"]:
        print(f"  changed L{x['line']:03d} [{clock(x['t'])}]\n    - {x['before']}\n    + {x['after']}")
    for x in r["notes"]:
        print(f"  note after L{x['after_line']:03d}: {x['text']}" if x["after_line"] else f"  note: {x['text']}")


if __name__ == "__main__":
    main()
