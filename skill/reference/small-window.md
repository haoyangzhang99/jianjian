# Full-screen visuals with the speaker in a small window

Here the visuals are the picture: the speaker fills the frame for the hook, then shrinks into a
small window (a circle in a corner) and the top two thirds show the cue's visuals, with a chapter
title, a progress marker, a show title and the subtitles inside the page. `--animations` can't do
this (it overlays clips on the full-frame recording), so build one HyperFrames composition for the
whole video and render it directly:

1. Make the clean cut first (`--no-burn`), and copy the MP4 named in `report.md` (muted
   `<video class="clip">`) and its audio (a separate `<audio class="clip">`) into the project's
   `assets/`.
2. Write the page from a template with a small build script: keep `animations.json` in source
   seconds and map every cue start, beat and chapter start onto the edit with jianjian's TimeMap
   (`jianjian.cuts.TimeMap` over `cuts.json` keep ranges), rounded to the frame grid. Read the
   final subtitles (`<name>.zh.srt` or your own reviewed `.srt`) into the same data.
3. One root timeline; each cue is its own layer, built by its own function and shown only between
   its start and end. The shrink is `transform` (scale, x, y) plus `clip-path: inset(... round
   ...)`, about 0.7 s, starting just before the first cue after the hook. Switch the subtitles from
   white with an outline (over video) to dark text (over the page) at the same moment.
4. Fill every gap longer than a few seconds with a title card for that passage: in this layout an
   empty top half looks broken, while in the overlay layout it was just the speaker. Cues that
   meant "cut back to the speaker" become large cards instead, as the speaker is always visible.
5. Keep templates outside the folder you render, animate with transforms only, and give each
   subtitle line its own element (docs/PITFALLS.md → Render and checks).
6. Before rendering the whole video, show the user three stills: the shrink, the most text-heavy
   card and the densest UI. On a first build also render a 10–30 s demo and wait for their OK, and
   when the look is still open, render the same few moments in several styles and let them pick
   from the stills: people choose a look from pictures, not from a description.
   Then `npx hyperframes lint`, and render with
   `npx hyperframes render <dir> --fps 60 --quality delivery -o <out>.mp4` (about 3 min for 3.5 min
   of 1080×1920 at 60 fps). QA as in [animations.md](animations.md), step 7, and compare the audio with `<name>_edited.mp4` at a few
   points (cross-correlation); an AAC track can come out one frame (about 21 ms) off, which is
   inaudible.
7. For a short video, speed up the approved render 1.2× ([short-video-opening.md](short-video-opening.md)) as the last step, so the build
   keeps working in edit time:
   `ffmpeg -i <out>.mp4 -filter_complex "[0:v]setpts=PTS/1.2,fps=60[v];[0:a]atempo=1.2[a]" -map "[v]" -map "[a]" -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart <out>_1.2x.mp4`.
   Check that the video and audio durations are both the original ÷ 1.2. The 1.2× file is the one
   to post; show the user that one.
   The other order also works: make the clean cut with `--speed 1.2` in step 1 and build the page
   on that timeline. The graphics are then rendered at their final timing and frame rate, and this
   step is skipped. Write in your notes that the cut is already sped up, so nobody speeds it twice.
8. A second-language version keeps the same timing: swap the on-screen text and the subtitles,
   nothing else. Latin text is much wider than Chinese at the same size, so check every line again.
