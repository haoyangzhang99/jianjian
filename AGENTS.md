# Agent instructions (Codex / Claude Code)

This folder is a local video-editing pipeline: it makes an MP4, and a Kdenlive project on request. The full usage guide for agents is
`skill/SKILL.md` — read it before running anything. Short version:

- Before editing a new video, ask the user which pause preset to use (`bin/jianjian presets`;
  skill/SKILL.md §0). There is no default, and the tool refuses to run without one. Add
  `--project kdenlive` only when they want to adjust the edit by hand.
- For a scripted solo talk (口播), also ask whether to go through the transcript first and
  recommend it: the speaker marks a flagged transcript, you cut from what they kept
  (skill/SKILL.md §4b; `tools/words_by_pause.py`, `tools/marking.py`, `tools/assemble_takes.py`).
- For Douyin / Xiaohongshu / Shorts, suggest the 3 / 15 / 30 s opening plan (hook, value,
  structure) and build the deliverable to it (skill/SKILL.md §0b).
- Run jobs with `bin/jianjian edit "<video>" --preset NAME [flags]`; check `<video>_edit/report.md` afterwards.
- `bin/jianjian doctor` checks the environment; `bash setup.sh` installs/repairs it.
- Don't touch the source video, earlier MP4s or existing Kdenlive projects; jianjian only adds new ones.
- Read docs/DECISIONS.md before changing the pipeline; run `.venv/bin/python -m pytest` after.
- Personal notes (episodes, names, paths) go in STATUS.md (git-ignored), never in tracked files.
- The user's editing habits go in `editing-style.local.md` (git-ignored): read it before each job,
  and after they accept a video offer to add what they chose this time (skill/SKILL.md §9).
- Every mistake or pitfall you hit goes into README.md → "Pitfalls" in the same change: what went
  wrong, why, and what to do (no personal details).
- Code: `jianjian/` — cli (commands), edit (the edit job, stage by stage), report (report.md), job (job.json, cache checks, transcript patches), media (probe),
  asr, cuts, edges (cut points in quiet), fillers, content (content-cut suggestions), subs, translate,
  inserts, cards, animations, kdenlive, render, validate, clips; `tools/` holds the
  scripted-talk scripts (words_by_pause, marking, assemble_takes, verify_words).
