# Scripted solo talk: the marking transcript (recommended default)

A person reading their own script says some sentences two or three times and misreads a few. They
know which take they want; you don't. The recommended way to cut a 口播 is to let them mark a
transcript first and cut from what they kept. It is the `script` answer to the `clean` question
([SKILL.md](../SKILL.md) §0); they can choose another.

1. **Read the script** (and the visual brief, if there is one) in the video's folder. If you can't
   find one, ask.
2. **Make the transcript:** `JIANJIAN talk transcript VIDEO [--lang zh|en]`. It transcribes each
   stretch of speech on its own (a whole-file pass can drop a retake that follows a long pause
   without a trace: docs/PITFALLS.md → Transcription) and writes the folder `<video>_talk/`:
   `words.json`, `transcript.md` and an untouched `transcript.orig.md`. One line per sentence or
   false start: `L012 [0:50] text` (`--english` for English instructions at the top).
3. **Flag it.** Tidy it against the script: split lines the tool joined (give a new line a number
   not used yet; lines are matched to the recording by their text, not their numbers), put every false start on its own line,
   correct names the recogniser got wrong. Then put a flag after each line's time, and a note on a
   `>` line under it where the flag needs explaining:

   | Flag | Use it for | Suggest |
   |---|---|---|
   | 🔁 | an abandoned take or false start | delete |
   | ✅ | the complete take of a retake | keep |
   | ❓ | two complete takes | they pick; say which you would keep and why |
   | ⚠️ | a wrong word, number or meaning with no retake to replace it | their call; quote the script |
   | 〰️ | a small difference from the script (a plural, a dropped "the") | keep |

   No flag means the line matches the script. Say in your message that you compared transcripts and
   did not listen, list the ⚠️ lines with their times, and ask them to listen to those. Check that
   every sentence of the script has at least one complete take, and say so. When the flags are in,
   copy the file over `transcript.orig.md` again (the base for the diff) and send the path.
4. **They edit the file.** They delete the lines they don't want, delete words inside a line to
   drop just those, and for a ⚠️ line they may record the sentence again and write the clip's path
   under the line. Don't start cutting until they send it back.
5. **Read their edit:** `JIANJIAN talk diff <folder>` lists the lines they deleted, the lines they
   changed inside and anything they wrote.
6. **Plan:** `JIANJIAN talk plan <folder>` writes `plan.json`: a `drop` for each run of deleted
   lines (from the first deleted word to the next kept line), and under `todo` what needs a
   decision:
   - words deleted inside a line: a suggested exact `cut` on the word times. A `drop` there snaps
     to the dip between the word's own syllables and leaves half of it;
   - a re-recorded clip (a path they wrote under a line): a suggested `drop` of that line with
     `clip` and `say` (where speech starts and ends in the clip). Transcribe the clip to check
     which line(s) it replaces: one clip can hold several sentences;
   - anything else they wrote.
   Move each item into `ops` (adjusted) or delete it. `assemble` refuses while `todo` isn't empty.
   A plan op is `{"drop": [about where the unwanted take starts, about where the next wanted words
   start]}`, `{"drop": …, "clip": FILE, "say": [start, end]}` or `{"cut": [start, end]}` (exact,
   frame-snapped; only between two dips).
7. **Assemble:** `JIANJIAN talk assemble <folder>` (`--dry-run` first prints the cut table). It
   places drops on the level envelope, not on word times, levels each clip to the recording's
   speech and writes `assembled.mov` (a new name if one exists) and `assembled.segments.json`.
8. **Check word by word:** `JIANJIAN talk verify <folder>` transcribes the assembled file and
   compares it with the lines they kept. Differences within a second of a cut come first: those
   are real faults until you have listened (half a word of the dropped take left in, the last word
   before a cut gone, a false start that neither transcript had shown). The rest is usually the
   recogniser. Fix the plan, assemble and verify again. A word glued to its neighbours, with no
   dip on either side, can't be cut cleanly: keep it and tell them.
9. **Cut the pauses:** `JIANJIAN edit <folder>/assembled.mov --brief <out>/brief.json` (the
   settings agreed in [SKILL.md](../SKILL.md) §0; `--speed 1.2` for a short-video talk). Write the subtitles from
   the lines they kept ([subtitles-review.md](subtitles-review.md)), not from the automatic cues.
10. **Report** the final length against the script's target, anything you could not cut and why, and
   that nobody has listened to the cuts yet: name the sentence at each replaced clip and each
   single-word cut so they can listen to those first. If it runs over, say by how much and what
   could still go (tighter pauses); don't cut arguments to make the target.

**Tighten in stages.** When they want more cut from a talk that's already assembled, write a
new plan with `"source": "assembled.mov"` and run `JIANJIAN talk assemble <folder> --plan tighten.json`
on it (a 1080p working copy takes about 2 minutes, the 4K original about 10) rather than starting
again from the original recording, and map the subtitles through the new
`.segments.json` instead of transcribing again. The assembled file is large (`--crf 14`, PCM audio):
`--crf 18` makes the video about 40% smaller and is still fine as a source.

A foreign-language quote inside the talk (an English quote in a Chinese video) may be missing or
looped in the transcript: transcribe that span in its own language (`--lang`) and use those words.

Small jobs (two or three retakes, nothing re-recorded) can skip the assembly: add
`{"words": [i, j], "kind": "restart", "cut": true}` per deleted span to `<out>/fillers.json`
(indices into `work/transcript_verbatim.json`), set the automatic candidates to `"cut": false`
unless they asked for filler cuts, and rerun with `--fillers`. Check each cut the same way: a word's
end time is often too early, so a syllable of the dropped take survives. Extend that word's `e`
with an entry in `work/transcript.patch.json` (`{"at": <its start>, "word": "<it>", "set": {"e": …}}`,
applied to both transcripts), then rerun. Don't edit the transcript files themselves: they are
rewritten on every run. Use `set` rather than `insert`/`delete` on the verbatim transcript once
fillers.json exists: those shift the word indices fillers.json refers to.
