"""Assemble the source for a scripted solo talk from a plan (kept for older notes; the command is now
`jianjian talk assemble`, see jianjian/talk.py for the plan format).

    .venv/bin/python tools/assemble_takes.py plan.json assembled.mov [--dry-run] [--crf 14]
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from jianjian.talk import assemble, encode, unrotate  # noqa: E402,F401  (encode/unrotate: older imports)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("plan"); p.add_argument("out"); p.add_argument("--dry-run", action="store_true")
    p.add_argument("--crf", type=int, default=14)
    a = p.parse_args()
    plan = json.load(open(a.plan, encoding="utf-8"))
    r = assemble(plan, os.path.dirname(os.path.abspath(a.plan)), a.out, a.crf, a.dry_run)
    print("\n".join(r["rows"]))
    print(f"{r['segments']} segments, {r['seconds']}s of {r['of']}s, {r['fps']} fps")
    if not a.dry_run:
        print("wrote", a.out)


if __name__ == "__main__":
    main()
