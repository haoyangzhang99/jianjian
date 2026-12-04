# Scripted solo talk: the marking transcript (recommended default)

A person reading their own script says some sentences two or three times and misreads a few. They
know which take they want; you don't. The recommended way to cut a 口播 is to let them mark a
transcript first and cut from what they kept. It is the `script` answer to the `clean` question
([SKILL.md](../SKILL.md) §0); they can choose another.

1. **Read the script** (and the visual brief, if there is one) in the video's folder. If you can't
   find one, ask.
2. **Transcribe by pauses**, not only in one pass:
   `.venv/bin/python tools/words_by_pause.py VIDEO -o words.json --lang en`
   A whole-file pass can drop a retake that follows a long pause without a trace (docs/PITFALLS.md
   → Transcription).
3. **Make the transcript:** `.venv/bin/python tools/marking.py make words.json -o transcript.md`
   (`--english` for an English header). One line per sentence or false start: `L012 [0:50] text`.
   Tidy it against the script: split lines the tool joined, put every false start on its own line,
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
5. **Read their edit:** `.venv/bin/python tools/marking.py diff transcript.orig.md transcript.md`.
   Transcribe each re-recorded clip to see which line it replaces: one clip can hold several
   sentences.
6. **Assemble the source:** write a plan and run
   `.venv/bin/python tools/assemble_takes.py plan.json assembled.mov` (`--dry-run` first). A `drop`
   for each deleted line or run of lines, `clip` + `say` where a re-recorded sentence goes in, `cut`
   for a single word. It places the cuts on the level envelope, not on word times, and levels each
   clip to the recording's speech.
7. **Check word by word.** Transcribe `assembled.mov` with `words_by_pause.py` and diff it against
   the lines they kept (difflib over normalised words). Single-word noise is expected; look at
   every difference that sits at a cut. Typical faults: half a word of the dropped take left in,
   the last word before a cut gone, a false start that neither transcript had shown. Fix the plan
   and assemble again. After a single-word `cut`, transcribe just that sentence on its own. A word
   glued to its neighbours, with no dip on either side, can't be cut cleanly: keep it and tell them.
8. **Cut the pauses:** `JIANJIAN edit assembled.mov --preset … --no-burn` with the
   preset and speed agreed in [SKILL.md](../SKILL.md) §0 (`--speed 1.2` for a short-video talk). Write the subtitles from
   the lines they kept ([subtitles-review.md](subtitles-review.md)), not from the automatic cues.
9. **Report** the final length against the script's target, anything you could not cut and why, and
   that nobody has listened to the cuts yet: name the sentence at each replaced clip and each
   single-word cut so they can listen to those first. If it runs over, say by how much and what
   could still go (tighter pauses); don't cut arguments to make the target.

**Tighten in stages.** When they want more cut from a talk that's already assembled, run
`assemble_takes.py` again on the assembled file (a 1080p working copy takes about 2 minutes; the 4K
original about 10), not from the original recording, and map the subtitles through the new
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
