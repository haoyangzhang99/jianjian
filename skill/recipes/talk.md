# Recipe: talk — one person to camera, just the edit

A 口播: one speaker, usually from a script, often vertical for short-video feeds. The brief sets
`shorts` at 1.2× and −14 LUFS for short-video feeds, `youtube` at 1.0× for long-form.

## Steps

1. **`clean: script` (recommended when there is a script):** the speaker marks a transcript and
   you cut from what they kept: [../reference/marking-transcript.md](../reference/marking-transcript.md).
   This makes an assembled source; run `JIANJIAN edit assembled.mov --brief <out>/brief.json`.
   Checkpoint `marked-transcript`: wait for their marks.
   **`clean: fillers` or `pauses`:** `JIANJIAN edit <video>`; with fillers, review the list as in
   [../reference/fillers-review.md](../reference/fillers-review.md) (restarts and content cuts
   need the user's OK).
2. **Short-video feeds:** plan the first 30 seconds (hook, value, structure) and check it on the
   edited timeline: [../reference/short-video-opening.md](../reference/short-video-opening.md).
   Speed is 1.2× overall; don't ask again.
3. **Subtitles:** fix names and terms, then rerun with `--cues`:
   [../reference/subtitles-review.md](../reference/subtitles-review.md). Checkpoint `subtitles`.
4. **Result:** give the user the MP4 and the "Listen to these first" list from `report.md`
   ([../SKILL.md](../SKILL.md) §3). Checkpoint `final`.
5. After they accept it, offer to note their choices
   ([../reference/editing-style.md](../reference/editing-style.md)).
