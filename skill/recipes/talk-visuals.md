# Recipe: talk-visuals — one person to camera, with explainer visuals

The `talk` recipe, then visuals made with HyperFrames. Do the cut first and finish it: visuals are
timed to the final cut, and every recut means re-timing them.

## Steps

1. **The cut:** steps 1–2 of [talk.md](talk.md) (the marked transcript, the opening plan).
2. **Pick the layout** with the user:
   - **over the talk** (the speaker stays full screen, cards or diagrams appear beside or over
     them): [../reference/animations.md](../reference/animations.md);
   - **the speaker in a small window** (the visuals fill the screen; suits knowledge videos):
     [../reference/small-window.md](../reference/small-window.md).
   If the user has a template of their own (a skill or a folder), use it; otherwise start from
   `skill/animations/steps.html` (over the talk) or `jianjian visuals new` with the `plain`
   template (small window).
3. **Checkpoint `style`:** render three stills of one scene in different looks and let them
   choose (`JIANJIAN frames` puts stills side by side with their times). Don't build the whole video before this.
4. **Checkpoint `sample`:** render 10–30 s of the real video with the chosen look and wait for
   their OK.
5. **Build the rest**, then the subtitles (checkpoint `subtitles`,
   [../reference/subtitles-review.md](../reference/subtitles-review.md)) and the result with the
   "Listen to these first" list (checkpoint `final`, [../SKILL.md](../SKILL.md) §3). With the small
   window, cut a short video with `--speed 1.2` in step 1, so the page is built on its final timing.

**Two language versions** (brief answer `subtitles: two`): the edit makes both subtitle tracks and
a clean MP4; `jianjian visuals new <edit> --versions en,zh` then renders one video per language,
the text on the page in the same language as the subtitles
([../reference/small-window.md](../reference/small-window.md), step 3). Checkpoints `sample` and
`final` cover both videos.
