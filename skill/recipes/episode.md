# Recipe: episode — a conversation or podcast

Two or more people talking, usually long and horizontal. The brief sets `conversation` at 1.05×;
`clean: fillers` adds `--cut-fillers`.

## Steps

1. **Edit:** `JIANJIAN edit <video>`. A 60-min episode takes about 15–20 min.
2. **Checkpoint `content-cuts`:** read `fillers_review.md` and show the user the suggested content
   cuts (preamble, logistics, back-and-forth, restarts) as a table of time, reason and text; cut
   only what they approve. B-roll requests and clips to insert are in the same review:
   [../reference/fillers-review.md](../reference/fillers-review.md). Rerun with
   `--fillers <out>/fillers.json`.
3. **Subtitles:** names, places and terms are where the recogniser fails; fix them and rerun with
   `--cues` ([../reference/subtitles-review.md](../reference/subtitles-review.md)). Checkpoint
   `subtitles`.
4. **Result:** the MP4 and the "Listen to these first" list ([../SKILL.md](../SKILL.md) §3).
   Checkpoint `final`.
5. **Highlights** (when it also goes to short-video feeds; checkpoint `highlights`): pick and cut
   them from the finished MP4 as in [clips.md](clips.md).

A show with its own rules (names, series, highlight style) may have its own skill or notes in
`editing-style.local.md`; read them first.
