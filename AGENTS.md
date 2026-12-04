# Agent instructions (Codex / Claude Code)

This folder is a local video-editing pipeline: it makes an MP4, and a Kdenlive project on request. The full usage guide for agents is
`skill/SKILL.md` — read it before running anything; it sends you to one recipe per video type
(`skill/recipes/`) and to the reference you need (`skill/reference/`). Short version:

- Before editing a new video: `bin/jianjian intake <video>`, ask its open questions (at most four,
  in the user's language), `bin/jianjian brief <video> --answers answers.json`, give the user the
  confirmation sheet word for word, and only after their OK `bin/jianjian brief --confirm <out>`
  (skill/SKILL.md §0). `edit` refuses to run without a confirmed brief or explicit settings. Add
  `--project kdenlive` only when they want to adjust the edit by hand.
- A scripted solo talk (口播) with `clean: script`: the speaker marks a flagged transcript, you cut
  from what they kept (skill/reference/marking-transcript.md; `jianjian talk transcript / diff / plan /
  assemble / verify`).
- For Douyin / Xiaohongshu / Shorts, suggest the 3 / 15 / 30 s opening plan (hook, value,
  structure) and build the deliverable to it (skill/reference/short-video-opening.md).
- Run jobs with `bin/jianjian edit "<video>"` (settings from the brief); check `<video>_edit/report.md` afterwards.
- `bin/jianjian doctor` checks the environment; `bash setup.sh` installs/repairs it.
- Don't touch the source video, earlier MP4s or existing Kdenlive projects; jianjian only adds new ones.
- Read docs/DECISIONS.md before changing the pipeline; run `.venv/bin/python -m pytest` after.
- Personal notes (episodes, names, paths) go in STATUS.md (git-ignored), never in tracked files.
- The user's editing habits go in `editing-style.local.md` (git-ignored): read it before each job,
  and after they accept a video offer to add what they chose this time (skill/reference/editing-style.md).
- Every mistake or pitfall you hit goes into docs/PITFALLS.md in the same change: what went
  wrong, why, and what to do (no personal details).
- Code: `jianjian/` — cli (commands), edit (the edit job, stage by stage), brief (intake questions, brief.json, the confirmation sheet), review (where to listen first, the after-cut checks), report (report.md), job (job.json, cache checks, transcript patches), media (probe),
  asr, cuts, edges (cut points in quiet), fillers, content (content-cut suggestions), subs, translate,
  inserts, cards, animations, kdenlive, render, validate, clips, talk and envelope (a scripted talk:
  the marking transcript, the plan, assembly on the level envelope, the word-by-word check);
  `tools/` holds verify_words, vm_smoke and shims for the older scripted-talk scripts.
